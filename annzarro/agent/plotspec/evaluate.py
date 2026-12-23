"""The numbers the data decides, for a plot specification (design-0100-plot-spec.md 11; M3B-PLAN lane 10).

``evaluate(spec, document, open_reader, ...)`` walks ``spec["order"]`` once and gives each element its ``numbers``: for each rule of its steps and
each output the rule declares in the registry (``static/js/panels/schema/rules.js``), ``{"value", "by", "type"}`` or ``{"value": null, "why"}``.
The function of a rule is in ``annzarro/agent/plotspec/evaluators/``: where the product's math is Python it builds the request the page would send
and runs the product's own ``parse_request``, ``plan`` and ``compute``; where it is JavaScript it calls the reference function that the tests hold
equal to the page. A function is ``fn(ctx, node_id, node, step) -> {output name: value}``; this module does not know a rule.

What this module owns, and nothing else does:

- the gate: ``agent.values`` and the grant's Values tick (``numbers_allowed``), checked before any reader is opened or column read;
- one evaluation at a time for a holder (``busy``), the time budget (a node not reached is ``time``), the answer's size (``size``);
- the bounds of every kind of output, through ``bounds.present``, and no number is added to an answer that is not a declared output;
- why a number is missing: a node's status, ``no_reference`` (a pseudocode rule), ``needs_page`` (an output the page owns), ``refused`` (the
  product's own refusal, with its reason), ``decided_at_open``.
"""
import copy
import hashlib
import json
import math
import logging
import threading
import time
from typing import NamedTuple

import numpy as np

from annzarro.agent import facts
from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec.evaluators import EVALUATORS, _normalize
from annzarro.core import names_gateway

log = logging.getLogger(__name__)

TIME_BUDGET_S = 10.0                       # design 11.3 "Budget" and Q39 (chosen: describe's STATS_BUDGET_S)
ANSWER_MAX_BYTES = 256 * 1024              # design section 2; the tool lane passes its own constant
SUBSET = "view#subset"
RETRY_AFTER_S = 5                          # chosen: what a busy answer says about when to ask again

_RUNNING = {}
_RUNNING_LOCK = threading.Lock()


class Refused(Exception):
    """The product would refuse this (a cost limit, a source it cannot read); ``reason`` is the product's own word, ``limit`` its limit if any,
    ``hint`` what the agent can do instead (a fixed sentence: it stands in the answer, ``message`` does not)."""

    def __init__(self, reason, message=None, limit=None, hint=None):
        super().__init__(message or reason)
        self.reason, self.limit, self.hint = reason, limit, hint


class Column(NamedTuple):
    """One value per cell of the cells shown: ``kind`` is cell_sources' (number, bool, text, category, set), ``categories`` the level list of a category."""
    values: np.ndarray
    kind: str
    categories: list


def numbers_allowed(values_setting, grant_tick):
    """Whether numbers may be given: ``agent.values`` is on and the grant ticked Values for the dataset (Q32 (a): the existing scope).

    The one place that decides; answer (b) of Q32 would add a second argument here and one line in ``evaluate``, answer (c) would remove it.
    """
    return bool(values_setting) and bool(grant_tick)


_UNSET, _FAILED = object(), object()


class Context:
    """What an evaluator may use: the reader (opened on first use), the shown rows, the document, and what earlier nodes made."""

    def __init__(self, spec, document, open_reader, clock, site=None):
        self.spec, self.document, self.clock = spec, document, clock
        self.site = site                       # {"subset_threshold", "subset_size", "subset_seed", "large_plot_points"} of the server, or None for the built-in lines
        self._open, self._opened = open_reader, None
        self._rows = _UNSET                    # the cells shown: sorted dataset rows, None for every cell, unset until ``view#subset`` has run
        self.raw = {}                          # node id -> {rule id: what its function returned}
        self.columns = {}

    @property
    def rows(self):
        """The cells shown (sorted dataset rows; None is every cell). Reading it before the subset was resolved is a bug, not "every cell"."""
        if self._rows is _UNSET:
            raise RuntimeError("the cells shown are read before view#subset was evaluated")
        if self._rows is _FAILED:
            raise Refused("subset_not_resolved", "the subset could not be resolved, nor the default for this dataset")
        return self._rows

    @rows.setter
    def rows(self, value):
        self._rows = value

    def rows_failed(self):
        self._rows = _FAILED

    @property
    def reader(self):
        return self._reader_and_path()[0]

    @property
    def path(self):
        return self._reader_and_path()[1]

    def _reader_and_path(self):
        if self._opened is None:
            self._opened = self._open()
        return self._opened

    def config(self, panel):
        """The configuration of a panel of the document as the page reads it (``{}`` when it has none): the stored one through ``evaluators/_normalize``."""
        view = self.document.get("view") if isinstance(self.document.get("view"), dict) else {}
        layout = view.get("layout") if isinstance(view.get("layout"), dict) else {}
        configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else self.document.get("panelConfigs") or {}
        found = configs.get(panel)
        return _normalize.config_of(panel, found) if isinstance(found, dict) else {}

    def result(self, node_id, rule_id):
        """What the function of ``rule_id`` returned for ``node_id`` (a rule id without its version), or None where it made nothing."""
        return (self.raw.get(node_id) or {}).get(rule_id)

    def read_source(self, source, rows="shown"):
        """The value of a node's source for each shown cell (``rows="shown"``) or every cell (None), as a ``Column``; memoised.

        Raises:
            Refused: The product's reader refuses the source (a missing column, a type that is no stored column, too many levels).
        """
        from annzarro.core import cell_sources
        from annzarro.core.gene_score import ScoreError
        rows = self.rows if rows == "shown" else rows
        typed = {"type": source.get("slot"), "key": source.get("key"), "column": source.get("column")}
        typed = {k: v for k, v in typed.items() if v is not None}
        key = (json.dumps(typed, sort_keys=True), None if rows is None else hashlib.sha1(np.ascontiguousarray(rows).tobytes()).hexdigest())
        if key in self.columns:
            return self.columns[key]
        parts, kind, categories = [], None, []
        try:
            for slab in cell_sources.column(self.reader, self.path, typed, rows):
                parts.append(np.asarray(slab.values))
                kind, categories = slab.kind, (getattr(slab, "categories", None) or categories)
        except ScoreError as e:
            raise Refused(getattr(e, "reason", "refused"), str(e)) from e
        values = np.concatenate(parts) if parts else np.empty(0)
        self.columns[key] = Column(values, kind, list(categories or []))
        return self.columns[key]


# ------------------------------------------------------------------------------------------------ one answer

def evaluate(spec, document, open_reader, *, values_setting, grant_tick, numbers=True, panel=None, holder="", clock=time.monotonic,
             budget_s=TIME_BUDGET_S, max_bytes=ANSWER_MAX_BYTES, page_numbers=None, strict=False, site=None):
    """The specification with its numbers (a copy; ``spec`` is not changed).

    Args:
        spec: What ``plotspec.build.build`` returns for ``document``.
        document: The panel set the specification was built from (an evaluator reads the configurations it needs).
        open_reader: ``() -> (reader, dataset_path)``; called on the first read and never before the gate passes.
        values_setting: ``agent.values``. grant_tick: the grant's Values tick for the dataset.
        numbers: False gives the rules alone and reads nothing (the argument ``numbers`` of the tool).
        panel: Only the numbers of this panel (what it depends on is computed, not shown).
        holder: Who may run one evaluation at a time (the grant); a second call while one runs is ``busy``.
        clock: A monotonic clock in seconds (tests move it). budget_s: the time budget. max_bytes: the answer's size limit.
        page_numbers: ``{node id: {rule id@version: {output: {"value", "by": "page", "at"}}}}`` of the page's upload whose document hash equals this one.
        strict: Raise what an evaluator raises that is not a refusal (tests); otherwise it is ``refused`` with the reason ``failed``.
        site: ``{"subset_threshold", "subset_size", "subset_seed", "large_plot_points"}``, the server's lines (``agent.check.site_defaults()``
            gives the built-in or configured ones; None: the built-in ones). The first three decide the default subset, the last the plot size
            above which the page draws in large-plot mode (a plot over it gets no number from a Cell Plot). A subset that is refused or
            fails is replaced by the default, as the page does, and ``view.subset.fallback`` says so.

    Returns:
        The specification with ``numbers: {"status", "seconds", ...}`` and, where numbers are given, ``numbers`` on its nodes and on ``view.subset``.
        ``status`` is ``ok``, ``partial``, ``not_allowed``, ``off`` or ``busy``.
    """
    answer = copy.deepcopy(spec)
    if not numbers:
        answer["numbers"] = {"status": "off"}
        return answer
    registry = facts.rules()
    if not numbers_allowed(values_setting, grant_tick):                     # before a reader is opened or a column read
        answer["numbers"] = {"status": "not_allowed"}
        _fill_why(answer, registry, "not_allowed", [SUBSET] + list(answer["nodes"]))
        return answer
    with _one_at_a_time(holder) as free:
        if not free:
            answer["numbers"] = {"status": "busy", "retry_after_s": RETRY_AFTER_S}
            _fill_why(answer, registry, "busy", [SUBSET] + list(answer["nodes"]))
            return answer
        started = clock()
        ctx = Context(answer, document, open_reader, clock, site)
        wanted = _wanted(answer, panel)
        todo = [n for n in answer.get("order", []) if n in wanted]
        status, subset_key = "ok", None
        for node_id in answer["nodes"]:                                    # an element `order` leaves out (cyclic, blocked, unresolved) has no number but why
            if node_id not in set(answer.get("order", [])) and node_id in wanted_all(answer, panel):
                _node(ctx, answer, registry, node_id, {}, strict, _shown(node_id, panel, answer))
        for index, node_id in enumerate(todo):
            if clock() - started > budget_s:                               # spent in ``order``: the rest is not reached
                _fill_why(answer, registry, "time", [n for n in todo[index:] if _shown(n, panel, answer)])
                status = "partial"
                break
            made = _node(ctx, answer, registry, node_id, page_numbers or {}, strict, _shown(node_id, panel, answer))
            if node_id == SUBSET:
                subset_key = made
        answer["numbers"] = {"status": status, "seconds": round(clock() - started, 3), "subset_key": subset_key}
        if _size(answer) > max_bytes:
            answer["numbers"]["status"] = "partial"
            _cut_to_size(answer, registry, max_bytes, todo)
        return answer


class _one_at_a_time:
    """``with _one_at_a_time(holder) as free``: free is False when that holder already has an evaluation running."""

    def __init__(self, holder):
        self.holder, self.free = holder, False

    def __enter__(self):
        with _RUNNING_LOCK:
            self.free = self.holder not in _RUNNING
            if self.free:
                _RUNNING[self.holder] = True
        return self.free

    def __exit__(self, *exc):
        if self.free:
            with _RUNNING_LOCK:
                _RUNNING.pop(self.holder, None)


def wanted_all(answer, panel):
    """Every element id that may hold numbers: all, or those of ``panel`` and everything they read."""
    if panel is None:
        return set(answer["nodes"]) | set(answer.get("order", []))
    return _wanted(answer, panel)


def _wanted(answer, panel):
    """The element ids to compute: all, or those of ``panel`` and everything they read."""
    order = answer.get("order", [])
    if panel is None:
        return set(order)
    if SUBSET in order:                                                        # the cells shown are the subset's, whichever panel is asked
        return _closure(answer, panel) | {SUBSET}
    return _closure(answer, panel)


def _closure(answer, panel):
    nodes, inputs = answer["nodes"], {}
    for src, to, _ in answer.get("graph", []):
        inputs.setdefault(to, []).append(src)
    want, stack = set(), [n for n in nodes if nodes[n].get("panel") == panel]
    while stack:
        n = stack.pop()
        if n not in want:
            want.add(n)
            stack.extend(inputs.get(n, []))
    return want


def _shown(node_id, panel, answer):
    return panel is None or node_id == SUBSET or (answer["nodes"].get(node_id) or {}).get("panel") == panel


def _holder_of(answer, node_id):
    """Where the numbers of an element are written: the node, or ``view.subset`` for the subset."""
    return answer["view"]["subset"] if node_id == SUBSET else answer["nodes"].get(node_id)


def _steps_of(answer, node_id):
    if node_id == SUBSET:
        s = answer["view"]["subset"]
        return [{"rule": s["rule"], **{k: s.get(k) for k in ("n", "seed", "where", "balance", "part")}}]
    return (answer["nodes"].get(node_id) or {}).get("steps") or []


def _split(rule_at):
    rule_id, _, version = rule_at.partition("@")
    return rule_id, version


def _why(registry, rule_at, why, **more):
    """``{output: {"value": None, "why": ...}}`` for each output the rule declares."""
    rule = registry.get(_split(rule_at)[0]) or {}
    return {name: {"value": None, "why": why, **more} for name in rule.get("outputs") or {}}


def _fill_why(answer, registry, why, node_ids):
    for node_id in node_ids:
        holder = _holder_of(answer, node_id)
        if holder is None:
            continue
        made = {step["rule"]: _why(registry, step["rule"], why) for step in _steps_of(answer, node_id)}
        made = {rule: outs for rule, outs in made.items() if outs}
        if made:
            holder["numbers"] = made


def _node(ctx, answer, registry, node_id, page_numbers, strict, shown):
    """Evaluate one element: its steps in order, then write the numbers when it is shown. Returns the subset's key for the subset."""
    holder = _holder_of(answer, node_id)
    if holder is None:                                                         # ``view#focus.*`` holds no number: it is only a name an element reads
        return None
    node = holder if node_id != SUBSET else {"steps": _steps_of(answer, node_id), "status": "ok", "inputs": []}
    written = {}
    refused = False
    status = node.get("status", "ok")
    for step in node.get("steps") or []:
        rule_at = step["rule"]
        rule_id, _ = _split(rule_at)
        rule = registry.get(rule_id) or {}
        outputs = rule.get("outputs") or {}
        if not outputs:
            continue
        mine = {}
        if status != "ok":
            mine = _why(registry, rule_at, status)
        else:
            try:
                mine = _run_step(ctx, registry, node_id, node, step, rule, page_numbers)
            except Refused as e:
                mine = _why(registry, rule_at, "refused", reason=e.reason, **{k: v for k, v in (("limit", e.limit), ("hint", e.hint)) if v is not None})
                refused = True
            except names_gateway.NotRead:                                      # names too large, or stored in a way that is not read (core/names_gateway.py)
                mine = _why(registry, rule_at, "refused", reason="names_not_read")
                refused = True
            except Exception as e:                                             # a bug is never an answer; tests run strict
                if strict:
                    raise
                log.exception("plot specification: %s of %s failed", rule_at, node_id)
                mine = _why(registry, rule_at, "refused", reason="failed")
                refused = True
        written[rule_at] = mine
    if shown and written:
        holder["numbers"] = {rule: outs for rule, outs in written.items() if outs}
    if node_id == SUBSET:
        if refused:
            _fall_back_to_auto(ctx, answer, strict)
        return _subset_key(answer["view"]["subset"], ctx)
    return None


def _run_step(ctx, registry, node_id, node, step, rule, page_numbers):
    """The function of one step and the bounded form of each output it declares; raises what the function raises, or what bounds refuse."""
    rule_at = step["rule"]
    rule_id, _ = _split(rule_at)
    outputs = rule.get("outputs") or {}
    ownerless = rule.get("pseudocode") or rule_id not in EVALUATORS               # no function: every server output says so below
    raw = {} if ownerless else (EVALUATORS[rule_id](ctx, node_id, node, step) or {})
    ctx.raw.setdefault(node_id, {})[rule_id] = raw
    unknown = set(raw) - set(outputs)
    if unknown and not rule.get("pseudocode"):
        raise ValueError(f"{rule_id} returned {sorted(unknown)}, which the registry does not declare for it")
    mine = {}
    for name, out in outputs.items():
        approx = bool(out.get("approx"))
        if out.get("by") == "page":
            given = (page_numbers.get(node_id) or {}).get(rule_at, {}).get(name)
            if isinstance(given, dict) and given.get("value") is not None:      # the page's number is bounded and cleaned as a server's is
                mine[name] = {**bounds.present(out["kind"], given["value"], approx=approx), "by": "page", "at": _clean_at(given.get("at"))}
            else:
                mine[name] = {"value": None, "why": "needs_page"}
        elif name in raw:
            mine[name] = {**bounds.present(out["kind"], raw[name], approx=approx), "by": "server"}
        elif ownerless:
            mine[name] = {"value": None, "why": "no_reference"}
        else:                                                                   # the function ran and gave no value for a name it declares
            mine[name] = {"value": None, "why": "not_computed"}
    return mine


AT_KEYS, AT_TEXT = 16, 128                  # what a page number's ``at`` may hold (chosen): that many keys, text of at most that many characters


def _clean_at(at):
    """What the page measured a number at (``{"points": 8090, ...}``): finite numbers and short text under short keys, at most ``AT_KEYS`` of them; else None."""
    if not isinstance(at, dict):
        return None
    out = {}
    for key, value in at.items():
        if len(out) >= AT_KEYS:
            break
        if not isinstance(key, str) or len(key) > AT_TEXT:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            continue
        if isinstance(value, float) and not math.isfinite(value):
            continue
        if isinstance(value, str) and len(value) > AT_TEXT:
            continue
        out[key] = value
    return out or None


def _fall_back_to_auto(ctx, answer, strict):
    """A subset the product refuses (or that failed) is replaced by the default for the dataset, as the page does; ``view.subset.fallback`` says so."""
    from annzarro.agent.plotspec.evaluators import subset as subset_evaluator
    fallback = {"to": "auto"}
    try:
        rows = subset_evaluator.auto_rows(ctx)
        ctx.rows = rows
        fallback["n"] = None if rows is None else int(len(rows))
    except Exception as e:                                                      # not even the default resolves: no later number reads the cells
        if strict and not isinstance(e, Refused):
            raise
        ctx.rows_failed()
        fallback["failed"] = True
    answer["view"]["subset"]["fallback"] = fallback


def _subset_key(subset, ctx):
    """A short name for the subset in force: the same name, the same cells."""
    body = {k: subset.get(k) for k in ("n", "seed", "where", "balance", "part")}
    rows = ctx._rows                                                           # a subset with no function leaves them unset: the key says so
    body["rows"] = "unset" if rows is _UNSET or rows is _FAILED else None if rows is None else hashlib.sha256(np.ascontiguousarray(rows, dtype="<i8").tobytes()).hexdigest()
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _size(answer):
    return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "surrogatepass"))


def _cut_to_size(answer, registry, max_bytes, todo):
    """Over the limit: the numbers of the last elements in ``order`` become ``size``, one after the other, until the answer fits."""
    for node_id in reversed(todo):
        if _size(answer) <= max_bytes:
            return
        if _holder_of(answer, node_id) is not None and "numbers" in _holder_of(answer, node_id):
            _fill_why(answer, registry, "size", [node_id])
