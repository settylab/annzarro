"""What a plot shows, as a specification an agent can rebuild: ``annzarro panel-sets spec`` and the ``plot_spec`` tool are this function.

:func:`plot_spec` reads a panel set and the metadata of its dataset, runs tiers 0 to 2 of the check first (their findings come back in
``findings``: a specification of a broken set must say where it is broken), builds the specification
(:func:`annzarro.agent.plotspec.build.build`: rules and steps, no data read), optionally narrows it to one panel and what it is computed
from, and fits the answer to :data:`MAX_ANSWER_BYTES` (:func:`_finish`, the one final boundary).

**The numbers** (what the data decides: a range, a count) come from one call into ``annzarro.agent.plotspec.evaluate``, made only when
the caller asked for them. Without Values (``values``: ``agent.values`` and the grant's Values scope) the call is made with both gates shut: it
opens no reader and says ``{"value": null, "why": "not_allowed"}`` on every output the rules declare. Where the evaluator is not part of this
build, ``numbers.status`` is ``unavailable`` and the answer is the specification without numbers (:func:`_evaluator`). The specification and the
numbers are of one ``site`` (:func:`site_lines`): the subset and large-plot lines the page reads.

The order is: build, narrow to ``panel``, evaluate the **raw** specification (the evaluator looks configurations up by the document's own
ids and reads columns by their own names), then clean the result, numbers included. The evaluator is given no ``panel``: the narrowed
specification is already the panel and what it is computed from, and a second narrowing would lose the subset's edges.
"""
from __future__ import annotations

import contextvars
import importlib
import importlib.util
import json
import logging
import os
import re
from typing import Any, Callable, Dict, Optional

from annzarro.agent import check as check_module
from annzarro.agent.check import check_panel_set, panel_type_of
from annzarro.agent.describe import escaped, label
from annzarro.agent.plotspec.redact import is_protected
from annzarro.headless.errors import InputError

logger = logging.getLogger(__name__)

__all__ = ["plot_spec", "site_lines", "numbers_given", "NoSuchPanel", "MAX_ANSWER_BYTES", "NUMBERS_BUDGET_S", "NUMBERS_STATUSES", "TEXT_CHARS"]

MAX_ANSWER_BYTES = 256 * 1024     # chosen (design 2): over it, the graph, the order and one line per panel are returned and `truncated` is true
NUMBERS_BUDGET_S = 10.0           # chosen (design 11.3, Q39): the seconds the numbers of one call may take, as ``describe``'s ``STATS_BUDGET_S``
TEXT_CHARS = 400                  # chosen: the longest text of a node (a column or gene name, a level) after it is cleaned
#: what ``numbers.status`` says: ``ok`` and ``partial`` come from the evaluator; the others are decided here
NUMBERS_STATUSES = ("ok", "partial", "not_allowed", "off", "busy", "unavailable")
_EVALUATOR = "annzarro.agent.plotspec.evaluate"


class _TooDeep(Exception):
    """The set nests deeper than ``setDepth``: it is not built (the check has said so)."""


class NoSuchPanel(InputError):
    """``panel`` names no panel of the set."""


#: What the code writes by POSITION, not from the document's text: the answer's own fields at the top (the numbers header too: its ``subset_key`` is a
#: hash), and of an element its aspect and the entries of its source (slot, key, axis, column of the data it reads) **that are structure**: a word of the
#: answer, a name the dataset lists, an embedding's dimension number. Neither redaction (input side or output pass) rewrites them: a short or numeric cell
#: name (the pandas default index, ``0``..``n-1``) is not a column called ``0``. An entry that is none of these is the document's own text (a wrong slot, a
#: key it made up) and is redacted like any other.
STRUCTURE_TOP = ("spec", "version", "annzarro", "document_sha256", "numbers")
_DIMENSION = re.compile(r"[0-9]+")


def _structural(field: str, value: Any, structure: Any, entry: Any = None) -> bool:
    """Whether the value ``value`` of the element's field ``field`` (``aspect``, or an entry of a source ``entry``) is structure, by position and by what it is.
    A ``column`` of digits (any number of them) is a dimension number only in an entry that reads a listed embedding (slot ``obsm`` or ``varm``, a key the
    dataset lists): a number anywhere else is data, and a cell named ``1000`` does not rewrite the column ``1000`` of an embedding."""
    if not isinstance(value, str):
        return False
    if field == "aspect":
        return ":" not in value and is_protected(value)
    if is_protected(value) or (field in ("key", "column") and value in structure):
        return True
    return (field == "column" and isinstance(entry, dict) and entry.get("slot") in ("obsm", "varm") and isinstance(entry.get("key"), str) and entry.get("key") in structure
            and bool(_DIMENSION.fullmatch(value)))


def _clean(value: Any, ids: Optional[Dict[str, str]] = None, limit: int = TEXT_CHARS, escape: bool = False, shown: Optional[Callable[[Any], Any]] = None) -> Any:
    """Every string of ``value``, dict keys included, as one cleaned line (``describe.label``): a name from the dataset or the document is
    a value, never markup. ``ids`` maps an element id (and a panel id) to its cleaned form, so an id reads the same wherever it stands.
    Under ``steps`` and ``numbers`` (``escape``) a string is escaped, not collapsed (``describe.escaped``): a spec an agent rebuilds from keeps each level.
    ``shown`` (without Values, a stored set's redaction of ONE value, ``CheckResult.shown``) is applied to each string BEFORE it is cleaned and cut."""
    ids = ids or {}
    if isinstance(value, str):
        if value in ids:
            return ids[value]
        text = shown(value) if shown is not None else value
        return escaped(text, limit) if escape else label(text, limit)
    if isinstance(value, (list, tuple)):
        return [_clean(v, ids, limit, escape, shown) for v in value]
    if isinstance(value, dict):
        out: Dict[Any, Any] = {}
        for k, v in value.items():
            key = _clean(k, ids, limit, escape, shown) if isinstance(k, str) else k
            if key in out:                                   # two keys that read alike once redacted or cleaned stay two (``~2``, ``~3``...), as ids do
                n, base = 1, key
                while key in out:
                    n += 1
                    key = f"{base}~{n}"
            out[key] = _clean(v, ids, limit, escape or k in ("steps", "numbers"), shown)
        return out
    return value


def _shown_panel(pid: str, shown: Callable[[Any], Any]) -> str:
    """A panel id as the answer shows it: the id redacted as a whole, and, if that rewrote the panel type the code wrote at its start (``cell-plot`` of
    ``cell-plot-a``), the type put back before the rest, redacted on its own. (Redacted by parts always, a cell named ``1`` would rewrite the ``1`` of ``cell-plot-1``.)"""
    out = shown(pid)
    kind = panel_type_of(pid)
    if kind and pid.startswith(kind + "-") and is_protected(kind) and not out.startswith(kind + "-"):
        rest = shown(pid[len(kind) + 1:])
        if out.endswith(rest):          # only a redaction that found a name INSIDE the id (a table of whole strings, as free text has, writes the id as one label)
            return kind + "-" + rest
    return out


def _shown_id(nid: str, panel: Any, shown: Optional[Callable[[Any], Any]]) -> str:
    """An element or panel id as the answer shows it (redacted by ``shown``) with the parts the code wrote by position kept: the panel type of the
    panel, the aspect of an element (``score`` of ``gene-signature-a#score``, ``column`` of ``cell-table-a#column:key``: what follows a colon is a name and
    is redacted), and the ``view#`` of the view's own elements. ``panel`` is the id's panel when it is an element of one."""
    if shown is None:
        return nid
    left = panel if isinstance(panel, str) and panel and nid.startswith(panel + "#") else "view" if nid.startswith("view#") else None
    if left is not None:
        head, sep, tail = nid[len(left) + 1:].partition(":")
        if is_protected(head):
            return (_shown_panel(left, shown) if left != "view" else left) + "#" + head + (sep + shown(tail) if sep else "")
    return _shown_panel(nid, shown)


def _clean_ids(names: Any, shown: Optional[Callable[[Any], Any]] = None, panels: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """The cleaned form of each element or panel id of ``names`` (redacted first by ``shown``, but for what the code wrote: :func:`_shown_id`; ``panels``
    maps an element id to its panel); two that clean to the same text stay two (``~2``, ``~3``...)."""
    out: Dict[str, str] = {}
    taken: set = set()
    for nid in names:
        base = label(_shown_id(nid, (panels or {}).get(nid), shown) if isinstance(nid, str) else nid, TEXT_CHARS - 4)
        clean, n = base, 1
        while clean in taken:
            n += 1
            clean = f"{base}~{n}"
        taken.add(clean)
        out[nid] = clean
    return out


_HELD = re.compile("\x00([0-9]+)\x00")


def _is_view_id(value: str) -> bool:
    """An id of the view's own elements (``view#subset``): the code writes both parts."""
    return value.startswith("view#") and is_protected(value[5:].partition(":")[0])


def keeping_structure(redact_all: Callable[[Any], Any], structure: Any = frozenset(), ids: Any = frozenset()) -> Callable[[Any], Any]:
    """``redact_all`` applied to an answer without the fields the code writes by position (:data:`STRUCTURE_TOP`, the ``rules`` text, an element's aspect
    and source entries that :func:`_structural` calls structure, the ``why`` of a ``not_captured`` entry, and each id of ``ids``, wherever it stands, key
    or value: the element and panel ids as the answer wrote them, whose code-written parts the input side kept and whose names it redacted): each is
    replaced by a placeholder before and put back, in its place, after. The answer is cleaned before this (a control character is a space), so a
    placeholder is no text of the answer."""
    def run(answer: Any) -> Any:
        if not isinstance(answer, dict):
            return redact_all(answer)
        held: list = []

        def hold(value: Any) -> str:
            held.append(value)
            return f"\x00{len(held) - 1}\x00"

        def entry(source: Any) -> Any:
            return {k: (hold(v) if _structural(k, v, structure, source) else v) for k, v in source.items()} if isinstance(source, dict) else source

        def uncaptured(items: Any) -> Any:
            return [{k: (hold(x) if k == "why" and isinstance(x, str) else x) for k, x in i.items()} if isinstance(i, dict) else i for i in items]

        def node(v: Any) -> Any:
            if not isinstance(v, dict):
                return v
            out = dict(v)
            if isinstance(v.get("not_captured"), list):
                out["not_captured"] = uncaptured(v["not_captured"])
            if _structural("aspect", v.get("aspect"), structure):
                out["aspect"] = hold(v["aspect"])
            if isinstance(v.get("source"), dict):
                out["source"] = entry(v["source"])
            if isinstance(v.get("sources"), list):
                out["sources"] = [entry(x) for x in v["sources"]]
            return out
        def keep_ids(v: Any, depth: int = 0) -> Any:
            if isinstance(v, str):
                return hold(v) if v in ids or _is_view_id(v) else v
            if depth > 300:
                return v
            if isinstance(v, dict):
                return {(keep_ids(k, depth + 1) if isinstance(k, str) else k): keep_ids(x, depth + 1) for k, x in v.items()}
            if isinstance(v, list):
                return [keep_ids(x, depth + 1) for x in v]
            return v
        rest = {k: keep_ids(hold(v) if k in STRUCTURE_TOP or k == "rules" else {n: node(x) for n, x in v.items()} if k == "nodes" and isinstance(v, dict) else v)
                for k, v in answer.items()}
        return _put_back(redact_all(rest), held) if held else redact_all(rest)
    return run


def _put_back(tree: Any, held: list, depth: int = 0) -> Any:
    """``tree`` with each placeholder (a whole string) replaced by what it held."""
    if isinstance(tree, str):
        match = _HELD.fullmatch(tree)
        return held[int(match.group(1))] if match and int(match.group(1)) < len(held) else tree
    if depth > 300:
        return tree
    if isinstance(tree, dict):
        return {(_put_back(k, held, depth + 1) if isinstance(k, str) else k): _put_back(v, held, depth + 1) for k, v in tree.items()}
    if isinstance(tree, list):
        return [_put_back(v, held, depth + 1) for v in tree]
    return tree


def _evaluator():
    """The numbers lane's module, or None where this build has none. The one seam: ``evaluate(spec, document, open_reader, ...)`` returns a
    copy of ``spec`` with ``numbers`` on its nodes and the header ``numbers`` (``{"status": ..., "seconds": ...}``) on the answer."""
    if importlib.util.find_spec(_EVALUATOR) is None:
        return None
    return importlib.import_module(_EVALUATOR)


def site_lines(config: Any = None) -> Dict[str, Any]:
    """The lines the page reads, as the server serves them: the subset threshold, size and seed and the large-plot points, from a Flask
    config (``ui_subset_*``, ``ui_large_plot_points``, as ``core.subset.defaults`` reads them), else the built-in ones
    (:func:`annzarro.agent.check.site_defaults`). A value that is not a number is the built-in one."""
    out = dict(check_module.site_defaults())
    for name, key in (("subset_threshold", "ui_subset_threshold"), ("subset_size", "ui_subset_size"), ("subset_seed", "ui_subset_seed"),
                      ("large_plot_points", "ui_large_plot_points")):
        value = config.get(key) if config is not None else None
        try:
            if value is not None and not isinstance(value, bool):
                number = float(value)
                out[name] = int(number)                   # as core.subset.defaults: ``int(value)``
        except (TypeError, ValueError, OverflowError):
            pass
    out["subset_size"] = max(1, out["subset_size"])               # as core.subset.defaults
    return out


def _no_reader():
    raise RuntimeError("no reader is opened without Values")


def _numbers(spec: Dict[str, Any], document: Any, dataset: str, wanted: bool, allowed: bool, holder: str, room: int, site: Dict[str, Any]) -> Dict[str, Any]:
    """``spec`` with its ``numbers`` header, and its numbers where the evaluator gave any. The gate comes before anything is read: no
    ``numbers`` asked, no Values, no evaluator, and the evaluator checks Values again before it opens a reader. Without Values the evaluator is
    still called, with the flags false: it returns before any reader, and says ``{"value": null, "why": "not_allowed"}`` on every declared output.

    ``room`` is what the evaluator may spend of :data:`MAX_ANSWER_BYTES`: the rest of the answer (the check's findings, ``set``) and what
    cleaning will add are not in what it measures. It measures with :func:`_size`, the measure of this module (``test_the_two_sides_measure_one_size``).
    ``site`` is the one dict the specification was built with."""
    if not wanted:
        return {**spec, "numbers": {"status": "off"}}
    evaluator = _evaluator()
    if evaluator is None:
        return {**spec, "numbers": {"status": "unavailable" if allowed else "not_allowed"}}
    if not allowed:
        return evaluator.evaluate(spec, document, _no_reader, values_setting=False, grant_tick=False, numbers=True, panel=None, holder=holder,
                                  budget_s=NUMBERS_BUDGET_S, max_bytes=room, site=site)
    from annzarro.core import get_reader
    return evaluator.evaluate(spec, document, lambda: (get_reader(dataset), dataset), values_setting=allowed, grant_tick=allowed, numbers=True,
                              panel=None, holder=holder, budget_s=NUMBERS_BUDGET_S, max_bytes=room, site=site)


def _narrow(spec: Dict[str, Any], panel: str, redact: Optional[Callable[[Any], Any]] = None) -> None:
    """Keep ``panel``'s elements and every element they are computed from (the ancestors in the element graph), in place. A kept table filter
    keeps every column of its table: the page finds a condition's column by its key *and* by its title, and the graph links only the key's."""
    nodes = spec["nodes"]
    parents: Dict[str, set] = {}
    for a, b, _ in spec["graph"]:
        parents.setdefault(b, set()).add(a)
    shown = _clean_ids({v.get("panel"): None for v in nodes.values()})       # the panel as the answer writes it (``~2`` where two read alike)
    if redact is not None:      # without Values the guess is matched against the ids as the answer shows them: a right guess of a redacted id is a non-member
        shown = _clean_ids({v.get("panel"): None for v in nodes.values()}, redact)
        stack = [n for n, v in nodes.items() if shown.get(v.get("panel")) == panel]
    else:
        stack = [n for n, v in nodes.items() if v.get("panel") == panel or shown.get(v.get("panel")) == panel]
    if not stack:
        raise NoSuchPanel("The set has no panel of that name.")
    keep: set = set()
    while stack:
        n = stack.pop()
        if n not in keep:
            keep.add(n)
            stack.extend(parents.get(n, ()))
            here = nodes.get(n) or {}
            if here.get("aspect") == "filter":
                stack.extend(m for m, v in nodes.items() if v.get("panel") == here.get("panel") and str(v.get("aspect")).split(":")[0] == "column")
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


def numbers_given(answer: Dict[str, Any]) -> bool:
    """Whether the answer holds a number: some output with a value, by the server or the page (``view.subset`` has its own)."""
    def walk(value: Any) -> bool:
        if isinstance(value, dict):
            return (value.get("by") in ("server", "page") and value.get("value") is not None) or any(walk(v) for v in value.values())
        return isinstance(value, list) and any(walk(v) for v in value)
    return walk(answer.get("nodes")) or walk((answer.get("view") or {}).get("subset"))


def _strip_numbers(answer: Dict[str, Any]) -> None:
    """Every number out of the answer (the elements stay): the status is ``partial`` with ``why`` ``size``."""
    for node in (answer.get("nodes") or {}).values():
        node.pop("numbers", None)
    (answer.get("view") or {}).get("subset", {}).pop("numbers", None)
    status = (answer.get("numbers") or {}).get("status")
    if status in ("ok", "partial"):
        answer["numbers"] = {**answer["numbers"], "status": "partial", "why": "size"}


_PROTECTED = ("findings", "truncated", "left_out", "numbers", "status")    # what the generic cut leaves at the top: the answer's own account of itself
_LONG_TEXT = 2000                                                          # chosen: a string longer than this is cut to it when the answer is over
_CUT_DEPTH = 6                                                             # chosen: how deep the generic cut looks for a list or object to replace by its count
_REDACT_ROUNDS = 3                                                         # chosen: cut -> redact -> re-measure is repeated this often before the fixed minimal answer
_MEASURE_ERRORS = (RecursionError, ValueError, TypeError, OverflowError, MemoryError)    # what measuring can raise on a hostile tree: it is "does not fit"


#: the measure the final boundary cuts to: ``answer -> bytes`` of what is SENT. The default is :func:`_size`; ``plot_spec(..., measure=)`` sets it for the
#: duration of :func:`_finish` (the tool counts the JSON-RPC body, the command line its indented print).
_MEASURE: contextvars.ContextVar = contextvars.ContextVar("plot_spec_measure", default=_size)


def _fits(answer: Any) -> bool:
    try:
        return _MEASURE.get()(answer) <= MAX_ANSWER_BYTES
    except _MEASURE_ERRORS:
        return False


def _size_or_inf(value: Any) -> float:
    try:
        return _MEASURE.get()(value)
    except _MEASURE_ERRORS:
        return float("inf")


def _left_out_count(note: Dict[str, Any]) -> int:
    """How many findings a ``findings_truncated`` note says were left out: its ``count``, else the number its message begins with."""
    count = note.get("count")
    if isinstance(count, int) and not isinstance(count, bool):
        return max(count, 0)
    match = re.match(r"(\d+) more findings", str(note.get("message")))
    return int(match.group(1)) if match else 0


def _error_count(answer: Dict[str, Any]) -> int:
    """How many errors the answer holds or says it held (``errors_total``): what a cut may never lose. A ``findings_truncated`` note whose code
    has an error among the kept findings adds the errors it says were left out past the cap of ``check.MAX_FINDINGS_PER_CODE`` (the check
    lists no more of one code; the note is what remembers the rest)."""
    findings = answer.get("findings")
    listed = [f for f in findings if isinstance(f, dict)] if isinstance(findings, list) else []
    kept = sum(1 for f in listed if f.get("level") == "error")
    wrong = {f.get("code") for f in listed if f.get("level") == "error"}
    kept += sum(_left_out_count(f) for f in listed if f.get("code") == "findings_truncated" and f.get("value") in wrong)
    total = answer.get("errors_total")
    return max(kept, total if isinstance(total, int) and not isinstance(total, bool) else 0)


def _minimal(errors: int) -> Dict[str, Any]:
    """The answer of last resort, fixed in size whatever the input: its status, that it was cut, and how many errors there were."""
    findings = [{"level": "note", "code": "answer_truncated", "panel": None, "path": "",
                 "message": "The answer is too large for one call and nothing of it is left. Ask again with `panel` for one panel and what it is computed from."}]
    if errors:
        findings.append({"level": "error", "code": "errors_not_listed", "panel": None, "path": "", "message": f"The set has {errors} errors; none fit in one answer."})
    return {"status": "truncated", "truncated": True, "numbers": {"status": "partial", "why": "size"}, "set": None, "dataset": None, "nodes": {}, "rules": {},
            "graph": [], "order": [], "cycles": [], "findings": findings, "errors_total": errors, "left_out": ["answer"]}


def _went(answer: Dict[str, Any], name: str) -> None:
    left = answer.get("left_out")
    if not isinstance(left, list):
        left = answer["left_out"] = []
    if name not in left:
        left.append(name)


def _cut_numbers(answer: Dict[str, Any]) -> None:
    """Cleaning can grow what the evaluator fit into its room: the numbers go first."""
    _strip_numbers(answer)


def _cut_elements(answer: Dict[str, Any]) -> None:
    """The elements and the rules go and one line per panel stays (with the graph and the order). Done once: a second cut finds it done."""
    if answer.get("truncated") and answer.get("nodes") == {} and answer.get("rules") == {}:
        return
    answer["panels"] = _summary(answer)
    answer["nodes"], answer["rules"], answer["truncated"] = {}, {}, True
    answer["findings"].append({"level": "note", "code": "answer_truncated", "panel": None, "path": "",
                               "message": "The answer is too large for one call: the elements are left out. Ask again with `panel` for one panel and what it is computed from."})


def _cut_cycles(answer: Dict[str, Any]) -> None:
    if answer.get("cycles"):
        _went(answer, "cycles")
        answer["cycles_total"], answer["cycles"] = len(answer["cycles"]), []


def _cut_subset(answer: Dict[str, Any]) -> None:
    subset = (answer.get("view") or {}).get("subset")
    if isinstance(subset, dict):
        keys = [k for k in ("where", "balance", "part") if k in subset] + sorted(k for k in subset if k not in ("where", "balance", "part"))
        for key in keys:
            value = subset.get(key)
            if not _fits(answer) and key != "numbers" and isinstance(value, (list, dict)) and value:
                _went(answer, f"view.subset.{key}")
                subset[f"{key}_total"] = len(value)
                subset[key] = [] if key == "where" else None


def _cut_graph(answer: Dict[str, Any]) -> None:
    for key in ("graph", "order", "panels"):
        if not _fits(answer) and answer.get(key):
            _went(answer, key)
            answer[key] = {} if key == "panels" else []


def _cut_lesser_findings(answer: Dict[str, Any]) -> None:
    """The findings that are not errors go (the cut's own note stays)."""
    keep = [f for f in answer["findings"] if isinstance(f, dict) and (f.get("level") == "error" or f.get("code") == "answer_truncated")]
    if len(keep) < len(answer["findings"]):
        answer["errors_total"] = _error_count(answer)           # the ``findings_truncated`` notes go: what they count of errors stays here
        _went(answer, "findings")
        answer["findings"] = keep


def _cut_set(answer: Dict[str, Any]) -> None:
    for key in ("set", "dataset"):
        if not _fits(answer) and answer.get(key) is not None:
            _went(answer, key)
            answer[key] = None


def _cut_error_text(answer: Dict[str, Any]) -> None:
    """Only errors are left, and they keep what names them: their level, code, panel and path."""
    _went(answer, "findings")
    answer["findings"] = [{k: f[k] for k in ("level", "code", "panel", "path") if k in f} if isinstance(f, dict) and f.get("level") == "error" else f for f in answer["findings"]]


def _cut_long_text(answer: Dict[str, Any]) -> None:
    """Any string longer than :data:`_LONG_TEXT`, anywhere but in ``findings``, is cut to it (walked without recursion)."""
    stack: list = [(answer, k) for k in answer if k not in _PROTECTED]
    while stack:
        parent, key = stack.pop()
        value = parent[key]
        if isinstance(value, str) and len(value) > _LONG_TEXT:
            parent[key] = value[:_LONG_TEXT]
            _went(answer, "long_text")
        elif isinstance(value, dict):
            stack.extend((value, k) for k in value)
        elif isinstance(value, list):
            stack.extend((value, i) for i in range(len(value)))


def _cut_containers(answer: Dict[str, Any]) -> None:
    """Any list or object below the top, biggest first and shallowest level first, becomes its count (``<key>_total``) until the answer fits;
    ``left_out`` names its path. ``findings`` and the answer's own account of itself (:data:`_PROTECTED`) are not touched."""
    frontier: list = [("", answer)]
    estimate = _size_or_inf(answer)
    for depth in range(_CUT_DEPTH):
        candidates = []
        for path, holder in frontier:
            for key, value in list(holder.items()):
                if (depth == 0 and key in _PROTECTED) or not isinstance(value, (list, dict)) or not value:
                    continue
                candidates.append((_size_or_inf(value), f"{path}{key}", holder, key))
        for cand, name, holder, key in sorted(candidates, key=lambda c: -c[0]):
            if estimate <= MAX_ANSWER_BYTES and _fits(answer):
                return
            value = holder[key]
            _went(answer, name)
            holder[f"{key}_total"] = len(value)
            holder[key] = [] if isinstance(value, list) else None
            estimate = estimate - cand + 40 if cand != float("inf") and estimate != float("inf") else _size_or_inf(answer)      # measured again only when it may fit
        if estimate <= MAX_ANSWER_BYTES and _fits(answer):
            return
        estimate = _size_or_inf(answer)
        frontier = [(f"{name}.", item) for _, name, holder, key in candidates
                    for item in ([holder[key]] if isinstance(holder.get(key), dict) else []) if isinstance(item, dict)]
        frontier += [(f"{name}[].", item) for _, name, holder, key in candidates if isinstance(holder.get(key), list) for item in holder[key] if isinstance(item, dict)]
        if not frontier:
            return


def _cut_errors(answer: Dict[str, Any]) -> None:
    """The errors are kept last: the first K that fit, and ``errors_total`` says how many there were."""
    findings = answer["findings"]
    errors = [i for i, f in enumerate(findings) if isinstance(f, dict) and f.get("level") == "error"]
    total = _error_count(answer)

    is_error = set(errors)

    def with_first(k: int) -> list:
        first = set(errors[:k])
        return [f for i, f in enumerate(findings) if i in first or i not in is_error]

    low, high = 0, len(errors)                       # the largest k that fits (a prefix that fits keeps fitting when it is shorter)
    while low < high:
        mid = (low + high + 1) // 2
        answer["findings"] = with_first(mid)
        if _fits(answer):
            low = mid
        else:
            high = mid - 1
    answer["findings"] = with_first(low)
    if low < len(errors):
        _went(answer, "findings")
    answer["errors_total"] = total


#: the one cut policy, in order: each step runs only while the answer is over :data:`MAX_ANSWER_BYTES`
_CUTS = (_cut_numbers, _cut_elements, _cut_cycles, _cut_subset, _cut_graph, _cut_lesser_findings, _cut_set, _cut_error_text, _cut_long_text,
         _cut_containers, _cut_errors)


def _cut(answer: Dict[str, Any]) -> Dict[str, Any]:
    """``answer`` cut in place by :data:`_CUTS` until it fits, else the fixed minimal answer; what it returns always fits by :func:`_size`
    (and is never over unless :data:`MAX_ANSWER_BYTES` is under the minimal answer's own size)."""
    if _fits(answer):
        return answer
    errors = _error_count(answer)
    if not isinstance(answer.get("findings"), list):
        answer["findings"] = []
    for step in _CUTS:
        if _fits(answer):
            return answer
        try:
            step(answer)
        except Exception:                                # a step that cannot read a malformed part leaves it to the next
            logger.warning("a cut of the plot specification failed: %s", step.__name__)
    return answer if _fits(answer) else _minimal(errors)


def _finish(answer: Dict[str, Any], redact: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The one final boundary of ``plot_spec`` (library, tool and CLI share it): every field of ``answer`` is written, and this is the last
    thing done to it. The order is **cut, redact, re-measure, re-cut if over, fixed minimal answer**: the answer is cut to fit
    (:func:`_cut`), ``redact`` is applied to the cut answer and the result measured again (a redaction may grow it), and so on for at most
    :data:`_REDACT_ROUNDS` rounds; then :func:`_minimal`. The bytes measured are the bytes returned (``_size`` of the result is at most
    :data:`MAX_ANSWER_BYTES`); nothing here asserts or raises.

    ``redact`` is the hook of the cell-name redactor: a callable ``answer dict -> answer dict`` (it may work in place; default: identity) that
    must be idempotent. If it raises, the minimal answer is returned (it holds no name), never the unredacted one."""
    errors = _error_count(answer)
    current = _cut(answer)
    if redact is None:
        return current
    try:
        for _ in range(_REDACT_ROUNDS):
            current = redact(current)
            if _fits(current):
                return current
            current = _cut(current)
    except Exception:
        logger.warning("the redaction of a plot specification failed")
    return _minimal(max(errors, _error_count(current) if isinstance(current, dict) else 0))


def _fit(answer: Dict[str, Any]) -> None:
    """:func:`_finish` in place (``answer`` becomes what it returns)."""
    done = _finish(answer)
    if done is not answer:
        answer.clear()
        answer.update(done)


def _merge_findings(given: list, builder: list) -> list:
    """The check's findings and the builder's as one list: a builder finding the check already made (same code, panel and path) is not
    listed twice, and each code keeps at most ``check.MAX_FINDINGS_PER_CODE`` of them, as ``CheckResult.add`` does, with one
    ``findings_truncated`` note saying how many of the builder's were left out."""
    seen = {(f.get("code"), f.get("panel"), f.get("path")) for f in given}
    count: Dict[Any, int] = {}
    for f in given:
        count[f.get("code")] = count.get(f.get("code"), 0) + 1
    out, left = list(given), {}
    for f in builder:
        key = (f.get("code"), f.get("panel"), f.get("path"))
        if key in seen:
            continue
        seen.add(key)
        count[key[0]] = count.get(key[0], 0) + 1
        if count[key[0]] > check_module.MAX_FINDINGS_PER_CODE:
            left[key[0]] = left.get(key[0], 0) + 1
        else:
            out.append(f)
    out += [check_module.finding("note", "findings_truncated", f"{n} more findings with this code are not listed.", value=code, count=n) for code, n in left.items()]
    return out


def plot_spec(dataset: str, panel_set: Any = None, *, panel: Optional[str] = None, numbers: bool = True, values: bool = True,
              name: Optional[str] = None, holder: str = "shell", site: Optional[Dict[str, Any]] = None,
              measure: Optional[Callable[[Dict[str, Any]], int]] = None) -> Dict[str, Any]:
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
        site: The lines the page reads, as :func:`site_lines` gives them for the server's config (None: the built-in lines). The ONE dict the
            specification is built with and the numbers are computed with, so ``view.subset`` and every number are of the same cells.
        measure: ``answer -> bytes`` of what the caller SENDS (default: compact JSON, :func:`_size`). The final cut fits the answer to
            :data:`MAX_ANSWER_BYTES` by this measure, so the bound holds as sent: the tool counts its JSON-RPC body, the command line its
            indented print. The evaluator's ``room`` is still computed with :func:`_size` (it is advisory: the final cut handles the rest).

    Returns:
        A dict: the specification (``spec``, ``version``, ``nodes``, ``graph``, ``order``, ``rules``...), ``set`` (which set), ``numbers``
        (``{"status"}``, one of :data:`NUMBERS_STATUSES`), ``findings`` (the check's, errors first, then the builder's) and ``truncated``.

    Raises:
        InputError: The set or the dataset cannot be read. :class:`NoSuchPanel` (an InputError): ``panel`` is not in the set.
    """
    from annzarro.agent.plotspec.build import build
    site = {**check_module.site_defaults(), **(site or {})}
    checked = check_panel_set(dataset, panel_set, values=values, site=site)
    given = checked.as_dict()
    document = checked.document if isinstance(checked.document, dict) else {}
    info = {"name": label(name or os.path.basename(os.path.normpath(dataset)) or "dataset", 100), "n_obs": checked.dataset.get("cells"),
            "n_var": checked.dataset.get("genes")}
    too_deep = any(f.get("code") in ("document_too_deep", "not_json") for f in given["findings"])
    try:
        if too_deep:                                    # past ``setDepth`` (or unwritable) the set is not read again (the builder and the cleaning would recurse over it)
            raise _TooDeep()
        spec = build(document, dataset=info, site=site, values=values)
    except Exception as error:                                   # a set the check calls broken must still get its findings back
        if not isinstance(error, _TooDeep):
            logger.exception("the plot specification of a panel set could not be built")
        spec = {"spec": "annzarro.plot-spec", "version": "1.0", "dataset": info, "nodes": {}, "graph": [], "order": [], "cycles": [], "rules": {},
                "findings": [{"level": "error", "code": "not_specified", "panel": None, "path": "",
                              "message": "The set could not be specified; the findings of the check say what is wrong with it."}],
                "truncated": False}
    if panel is not None and spec["nodes"]:             # a set that could not be built has no panels to narrow to: its errors come back
        _narrow(spec, panel, checked.shown)
    order = {"error": 0, "warning": 1, "note": 2}
    given_findings = sorted(given["findings"], key=lambda f: order.get(f.get("level"), 3))
    try:
        growth = max(_size(_cleaned(spec, checked.shown, checked.structure)[0]) - _size({**spec, "findings": []}), 0)                     # what cleaning adds to the specification itself
        room = max(MAX_ANSWER_BYTES - _size({"set": given["set"], "findings": given_findings}) - growth, 0)
    except _MEASURE_ERRORS:                             # a tree that cannot be measured (a document the check calls not_json): the final boundary answers
        room = 0
    if too_deep:                                        # nothing was specified, so there is nothing to compute
        spec = {**spec, "numbers": {"status": "unavailable" if numbers else "off"}}
    else:
        spec = _numbers(spec, document, dataset, numbers, values, holder, room, site)   # on the raw ids and names, then cleaned
    answer, builder, ids = _cleaned(spec, checked.shown, checked.structure)
    answer["set"] = given["set"]
    answer["findings"] = sorted(_merge_findings(given["findings"], builder), key=lambda f: order.get(f.get("level"), 3))
    token = _MEASURE.set(measure or _size)
    try:
        return _finish(answer, redact=keeping_structure(checked.redaction, checked.structure, ids) if checked.redaction is not None else None)    # without Values: the one place a cell's name, or free text, is kept out (redact.py)
    finally:
        _MEASURE.reset(token)


def _cleaned(spec: Dict[str, Any], shown: Optional[Callable[[Any], Any]] = None, structure: Any = frozenset()) -> tuple:
    """``spec`` cleaned (every id the same wherever it stands, panel ids told apart like element ids), the builder's findings, cleaned apart, and the ids as written.
    ``shown``: the input-side redaction (see :func:`_clean`); it is not applied to the fields the code writes by position (:data:`STRUCTURE_TOP`,
    and :func:`_structural` of an element)."""
    builder = [_clean(f, limit=check_module.MAX_CHARS, shown=shown) for f in spec["findings"]]
    ids = _clean_ids({**{n: None for n in spec["nodes"]}, **{v.get("panel"): None for v in spec["nodes"].values() if isinstance(v.get("panel"), str)}}, shown,
                     {n: v.get("panel") for n, v in spec["nodes"].items() if isinstance(v, dict)})

    def node(v: Any) -> Any:
        if not isinstance(v, dict):
            return _clean(v, ids, shown=shown)
        out = {}
        for f, x in v.items():
            if f in ("source", "sources"):
                entries = [x] if isinstance(x, dict) else x
                if isinstance(entries, list) and all(isinstance(e, dict) for e in entries):
                    cleaned = [{_clean(k, ids, shown=shown): _clean(y, ids, shown=None if _structural(k, y, structure, e) else shown) for k, y in e.items()} for e in entries]
                    out[_clean(f, ids)] = cleaned[0] if isinstance(x, dict) else cleaned
                    continue
            if f == "not_captured" and isinstance(x, list):          # what the code says it leaves out (``why``) is not the document's text
                out[_clean(f, ids)] = [{_clean(k, ids): _clean(y, ids, shown=None if k == "why" else shown) for k, y in i.items()} if isinstance(i, dict)
                                       else _clean(i, ids, shown=shown) for i in x]
                continue
            out[_clean(f, ids)] = _clean(x, ids, shown=None if _structural(f, x, structure) else shown, escape=f in ("steps", "numbers"))
        return out

    def one(k: str, v: Any) -> Any:
        if k == "findings":
            return []
        if k == "rules":
            return v
        if k == "nodes" and isinstance(v, dict):
            return {_clean(n, ids): node(x) for n, x in v.items()}
        return _clean(v, ids, shown=None if k in STRUCTURE_TOP else shown)
    return {k: one(k, v) for k, v in spec.items()}, builder, frozenset(ids.values())
