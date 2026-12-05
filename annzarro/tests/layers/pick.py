"""The L1 picker: a budgeted maximum-coverage selection of tests.

Design: design-next/layered-testing-083.md, section 1.3. Pure library code, no
I/O except ``dumps`` and ``loads``; ``scripts/gate.py`` calls it for
``gate l1 pick / curve / check / evict / rename``.

One call picks one lane (browser or python) against one time budget.

Inputs
    tests      {node id: Test(file, cost seconds, cover = set of line keys)}
               A line key is a string "<language>:<path>:<line>", for example
               "js:static/js/main.js:120" or "py:annzarro/server/core.py:88".
    weights    {line key: weight}; a line missing from it weighs 1. See
               ``line_weight`` for the node-covered and churn factors.
    open_cost  {file: seconds}: the fixed cost of the first test of a file in a
               worker (module fixture: server start, browser launch).
    pins       {node id: reason}: always in, charged against the budget first.
    excluded   node ids that are never picked (open flakes, timing, real_data,
               WebKit parametrisations).

The loop (lazy greedy; valid because coverage gain is submodular)
    1. Start with the pins.
    2. Repeatedly take the test with the highest gain / marginal cost that still
       fits, where gain is the summed weight of its not yet covered lines and the
       marginal cost is cost + open cost if no test of its file is picked yet.
       Ties break by node id.
    3. Guard: compare with the pins plus the single best test, keep the better
       (this is what gives greedy its approximation bound for budgeted cover).
       The guard runs before the next two steps because they add no first cover.
    4. Second pass: a line may have a second covering test at half weight.
    5. Optional fill: cheapest unpicked tests first until the budget is spent.

Determinism: weights and costs are quantised to integers (weight units of 1/1000
and milliseconds) so sums do not depend on set iteration order, and ratios are
compared as exact fractions. The same input gives the same output under any
PYTHONHASHSEED and any input ordering.

Python 3.10 compatible.
"""
from __future__ import annotations

import heapq
import json
import math
from collections import namedtuple
from fractions import Fraction

WEIGHT_UNIT = 1000      # one unit of line weight = 1000 internal units
MIN_COST_MS = 1         # a test never costs less than this, so ratios stay finite

Test = namedtuple("Test", ["file", "cost", "cover"])
Pick = namedtuple("Pick", ["id", "seconds", "reason"])

REASON_GREEDY = "greedy"
REASON_SECOND = "second"
REASON_FILL = "fill"
PIN_PREFIX = "pin: "


class PinsExceedBudget(ValueError):
    """The pins alone cost more than the lane's budget."""


class UnknownTest(KeyError):
    """A pin or a kept pick is not in the universe."""


def _ms(seconds):
    return max(MIN_COST_MS, int(round(float(seconds) * 1000)))


def _units(weight):
    return int(round(float(weight) * WEIGHT_UNIT))


def line_weight(node_covered=False, node_factor=0.25, churn_commits=0, churn_cap=10):
    """Weight of one line.

    A line the Node suites already execute counts ``node_factor`` in the browser
    lane (pass node_covered=False for the Python lane). A line of a file with
    recent churn counts up to 2: 1 + min(1, commits / churn_cap), because faults
    land where changes land.
    """
    w = float(node_factor) if node_covered else 1.0
    return w * (1.0 + min(1.0, max(0.0, churn_commits) / float(churn_cap)))


def language(line_key):
    return line_key.split(":", 1)[0]


class _State(object):
    """Mutable pick state: what is chosen, what is covered, what budget is left."""

    def __init__(self, tests, w, cost_ms, open_ms, budget_ms):
        self.tests = tests
        self.w = w
        self.cost_ms = cost_ms
        self.open_ms = open_ms
        self.remaining = budget_ms
        self.count = {}          # line -> number of picked tests covering it
        self.picked = {}         # id -> [reason, charged ms]
        self.order = []          # ids in pick order
        self.opened = set()      # files with a picked test

    def copy(self):
        o = _State(self.tests, self.w, self.cost_ms, self.open_ms, self.remaining)
        o.count = dict(self.count)
        o.picked = {k: list(v) for k, v in self.picked.items()}
        o.order = list(self.order)
        o.opened = set(self.opened)
        return o

    def marginal(self, tid):
        f = self.tests[tid].file
        m = self.cost_ms[tid]
        if f not in self.opened:
            m += self.open_ms.get(f, 0)
        return m

    def gain(self, tid, second):
        g = 0
        count = self.count
        w = self.w
        for u in self.tests[tid].cover:
            c = count.get(u, 0)
            if c == 0:
                g += w.get(u, WEIGHT_UNIT)
            elif second and c == 1:
                g += w.get(u, WEIGHT_UNIT) // 2
        return g

    def first_cover_weight(self):
        w = self.w
        return sum(w.get(u, WEIGHT_UNIT) for u in self.count)

    def add(self, tid, reason):
        m = self.marginal(tid)
        self.remaining -= m
        self.picked[tid] = [reason, m]
        self.order.append(tid)
        self.opened.add(self.tests[tid].file)
        for u in self.tests[tid].cover:
            self.count[u] = self.count.get(u, 0) + 1
        return m


def _run_heap(state, candidates, key_of, by_file):
    """Lazy-greedy engine shared by the greedy, second and fill phases.

    ``key_of(tid)`` returns a sortable key (smaller is better) or None when the
    test is of no use or does not fit. Keys only grow as lines get covered, except
    when a file is opened (its tests get cheaper): those tests are pushed again.
    Returns the picks in order as (id, charged ms).
    """
    heap = []
    version = {}
    deferred = {}            # file -> tests that did not fit; they may after an open

    def push(tid):
        k = key_of(tid)
        if k is None:
            if state.marginal(tid) > state.remaining:
                deferred.setdefault(state.tests[tid].file, set()).add(tid)
            return
        version[tid] = version.get(tid, 0) + 1
        heapq.heappush(heap, (k, tid, version[tid]))

    for tid in candidates:
        push(tid)
    chosen = []
    while heap:
        k, tid, ver = heapq.heappop(heap)
        if tid in state.picked or version.get(tid) != ver:
            continue
        now = key_of(tid)
        if now is None:
            if state.marginal(tid) > state.remaining:
                deferred.setdefault(state.tests[tid].file, set()).add(tid)
            continue
        if now > k:                       # stale: it got worse, look again later
            version[tid] += 1
            heapq.heappush(heap, (now, tid, version[tid]))
            continue
        f = state.tests[tid].file
        was_open = f in state.opened
        chosen.append((tid, state.add(tid, None)))
        state.picked[tid][0] = None       # reason is set by the caller
        if not was_open:
            for other in by_file.get(f, ()):
                if other not in state.picked:
                    push(other)
            for other in sorted(deferred.pop(f, ())):
                if other not in state.picked:
                    push(other)
    return chosen


def _set_reason(state, chosen, reason):
    out = []
    for tid, ms in chosen:
        state.picked[tid][0] = reason
        out.append(tid)
    return out


def pick(tests, budget, weights=None, open_cost=None, pins=None, excluded=(),
         keep=None, fill=False, second_pass=True):
    """Pick tests for one lane. Returns a ``Result``.

    ``budget`` is seconds. ``keep`` is a list of (id, reason) picks to retain as
    they are (``evict`` uses it); pins are always retained. ``fill`` adds the
    cheapest unpicked tests until the budget is spent (the Python lane).
    """
    pins = dict(pins or {})
    open_cost = open_cost or {}
    weights = weights or {}
    excluded = set(excluded)
    keep = list(keep or [])

    w = {u: _units(x) for u, x in weights.items()}
    cost_ms = {t: _ms(v.cost) for t, v in tests.items()}
    open_ms = {f: int(round(float(s) * 1000)) for f, s in open_cost.items()}
    # floor: the plan must never exceed the budget
    budget_ms = int(math.floor(float(budget) * 1000 + 1e-6)) if budget > 0 else 0
    state = _State(tests, w, cost_ms, open_ms, budget_ms)

    # 1. pins first, then retained picks
    for tid in sorted(pins):
        if tid not in tests:
            raise UnknownTest(tid)
        state.add(tid, None)
        state.picked[tid][0] = PIN_PREFIX + pins[tid]
        if state.remaining < 0:
            raise PinsExceedBudget(
                "pins cost %.1f s of a %.1f s budget (at %s)"
                % ((budget_ms - state.remaining) / 1000.0, budget, tid))
    for tid, reason in keep:
        if tid in state.picked:
            continue
        if tid not in tests:
            raise UnknownTest(tid)
        state.add(tid, None)
        state.picked[tid][0] = reason
        if state.remaining < 0:
            raise PinsExceedBudget("kept picks exceed the budget at %s" % tid)

    candidates = sorted(t for t in tests if t not in state.picked and t not in excluded)
    by_file = {}
    for t in candidates:
        by_file.setdefault(tests[t].file, []).append(t)

    def greedy_key(st, second):
        def key(tid):
            m = st.marginal(tid)
            if m > st.remaining:
                return None
            g = st.gain(tid, second)
            if g <= 0:
                return None
            return -Fraction(g, m)
        return key

    # 2. greedy
    base = state.copy()
    chosen = _run_heap(state, candidates, greedy_key(state, False), by_file)
    _set_reason(state, chosen, REASON_GREEDY)

    # 3. guard: pins + the single best test alone
    best, best_gain = None, 0
    for tid in candidates:
        if base.marginal(tid) > base.remaining:
            continue
        g = base.gain(tid, False)
        if g > best_gain:
            best, best_gain = tid, g
    if best is not None and best_gain > state.first_cover_weight() - base.first_cover_weight():
        state = base
        state.add(best, None)
        state.picked[best][0] = REASON_GREEDY

    # 4. second pass: every line may have a second covering test at half weight
    if second_pass:
        rest = [t for t in candidates if t not in state.picked]
        by_file2 = {}
        for t in rest:
            by_file2.setdefault(tests[t].file, []).append(t)
        chosen = _run_heap(state, rest, greedy_key(state, True), by_file2)
        _set_reason(state, chosen, REASON_SECOND)

    # 5. fill, cheapest first
    if fill:
        rest = [t for t in candidates if t not in state.picked]
        by_file3 = {}
        for t in rest:
            by_file3.setdefault(tests[t].file, []).append(t)

        def fill_key(tid):
            m = state.marginal(tid)
            return m if m <= state.remaining else None
        chosen = _run_heap(state, rest, fill_key, by_file3)
        _set_reason(state, chosen, REASON_FILL)

    return _result(tests, w, state, budget, excluded)


def pick_prefix(tests, budget, weights=None, open_cost=None, pins=None, excluded=(), fill=False, second_pass=True,
                crumb_seconds=0.0, crumb_max_seconds=0.02):
    """``pick``, made monotone: the plan for a budget is the longest prefix of ONE budget-independent sequence.

    The sequence is what ``pick`` chooses with an unlimited budget (pins, then the crumbs, then greedy, the second pass and
    the fill, in that order); a budget keeps the picks whose running cost still fits and stops at the first that does not.
    So a bigger budget keeps everything a smaller one has and adds to it: never fewer tests, never less coverage (plain
    ``pick`` skips what does not fit and carries on, so a bigger budget could buy an expensive late test that crowded out
    hundreds of cheap ones). The price is the last few seconds of a budget going unspent.

    ``crumb_seconds``: tests of at most ``crumb_max_seconds`` each, cheapest first, take up to this many seconds right after
    the pins, before the coverage-first greedy; they keep the count of the many near-free tests (their assertions are the
    point of the Python lane) from depending on how the last greedy picks happen to land.
    """
    pins = dict(pins or {})
    excluded = set(excluded)
    open_cost = open_cost or {}
    big = 10 ** 9
    keep = []
    if crumb_seconds > 0:
        w = {u: _units(x) for u, x in (weights or {}).items()}
        cost_ms = {t: _ms(v.cost) for t, v in tests.items()}
        open_ms = {f: int(round(float(x) * 1000)) for f, x in open_cost.items()}
        st = _State(tests, w, cost_ms, open_ms, int(crumb_seconds * 1000))
        for tid in sorted(pins):
            if tid in tests:
                st.add(tid, None)
        st.remaining = int(crumb_seconds * 1000)
        for tid in sorted((t for t in tests if t not in pins and t not in excluded and cost_ms[t] <= crumb_max_seconds * 1000),
                          key=lambda t: (cost_ms[t], t)):
            if st.marginal(tid) > st.remaining:
                break
            st.add(tid, None)
            keep.append((tid, REASON_FILL))
    full = pick(tests, big, weights=weights, open_cost=open_cost, pins=pins, excluded=excluded, keep=keep, fill=fill,
                second_pass=second_pass)
    budget_ms = int(math.floor(float(budget) * 1000 + 1e-6)) if budget > 0 else 0
    w = {u: _units(x) for u, x in (weights or {}).items()}
    cost_ms = {t: _ms(v.cost) for t, v in tests.items()}
    open_ms = {f: int(round(float(x) * 1000)) for f, x in open_cost.items()}
    state = _State(tests, w, cost_ms, open_ms, budget_ms)
    for pk_ in full.picks:
        if state.marginal(pk_.id) > state.remaining:
            if pk_.reason.startswith(PIN_PREFIX.strip()):
                raise PinsExceedBudget("pins cost more than the %.1f s budget (at %s)" % (budget, pk_.id))
            break
        state.add(pk_.id, None)
        state.picked[pk_.id][0] = pk_.reason
    result = _result(tests, w, state, budget, excluded)
    # where the coverage-first part of the sequence ends: a budget below this never reaches the fill (the "cliff")
    end, running = 0.0, 0.0
    for pk_ in full.picks:
        running += pk_.seconds
        if pk_.reason != REASON_FILL:
            end = running
    result.greedy_end_seconds = end
    return result


CLIFF_MARGIN = 1.05


def cliff_problem(result, margin=CLIFF_MARGIN):
    """A message when ``result.budget`` is within ``margin`` above (or below) where the greedy part completes, else None.
    A small change of durations moves that point, and just below it the fill does not start at all (1,000 planned s picked
    1,285 Python tests where 1,010 picked 3,380, 2026-12-02), so a budget must sit at least ``margin`` above it."""
    end = getattr(result, "greedy_end_seconds", None)
    if end is None or result.budget >= end * margin:
        return None
    safe = int(math.ceil(end * margin / 10.0) * 10)
    return ("budget %.0f s is below %.0f%% of where the greedy part completes (%.0f s): the fill would start barely or not at "
            "all, and a small change of durations would move the plan across that cliff. Safe budgets: %d s or more "
            "(%d s, %d s, %d s)" % (result.budget, margin * 100, end, safe, safe + 50, safe + 100, safe + 200))


class Result(object):
    """The pick: ordered ``picks``, plus the numbers ``l1.json`` records."""

    def __init__(self, picks, budget, seconds, coverage, by_language, covered_lines,
                 universe_lines):
        self.picks = picks                  # [Pick] in pick order
        self.budget = budget                # seconds
        self.seconds = seconds              # planned seconds, file opens included
        self.coverage = coverage            # covered weight / universe weight
        self.by_language = by_language      # {lang: covered weight / universe weight}
        self.covered_lines = covered_lines
        self.universe_lines = universe_lines

    @property
    def ids(self):
        return [p.id for p in self.picks]

    def reasons(self):
        return {p.id: p.reason for p in self.picks}


def _result(tests, w, state, budget, excluded):
    universe = set()
    for t in tests.values():
        universe.update(t.cover)
    tot = {}
    got = {}
    for u in universe:
        L = language(u)
        x = w.get(u, WEIGHT_UNIT)
        tot[L] = tot.get(L, 0) + x
        if u in state.count:
            got[L] = got.get(L, 0) + x
    all_tot = sum(tot.values())
    all_got = sum(got.values())
    picks = [Pick(t, state.picked[t][1] / 1000.0, state.picked[t][0]) for t in state.order]
    return Result(
        picks=picks, budget=budget,
        seconds=sum(state.picked[t][1] for t in state.order) / 1000.0,
        coverage=(all_got / all_tot) if all_tot else 1.0,
        by_language={L: (got.get(L, 0) / tot[L]) for L in sorted(tot)},
        covered_lines=len(state.count), universe_lines=len(universe))


def curve(tests, budgets, **kwargs):
    """Coverage reached against budget: [(budget s, seconds used, coverage)].

    Answers whether the budget is the right size (``gate l1 curve``).
    """
    out = []
    for b in budgets:
        r = pick(tests, b, **kwargs)
        out.append((b, r.seconds, r.coverage))
    return out


# ---- the manifest (annzarro/tests/layers/l1.json) ---------------------------------

def manifest(lanes, meta=None):
    """Build the manifest dict. ``lanes`` is {lane name: Result}."""
    out = {"meta": dict(meta or {}), "lanes": {}}
    for name in sorted(lanes):
        r = lanes[name]
        out["lanes"][name] = {
            "budget": r.budget,
            "seconds": round(r.seconds, 3),
            "coverage": round(r.coverage, 6),
            "coverage_by_language": {L: round(v, 6) for L, v in r.by_language.items()},
            "tests": [{"id": p.id, "seconds": round(p.seconds, 3), "reason": p.reason}
                      for p in sorted(r.picks, key=lambda p: p.id)],
        }
    return out


def dumps(man):
    """Deterministic text, one test per line, so a re-pick reads as a diff."""
    lines = ["{"]
    lines.append('  "meta": %s,' % json.dumps(man.get("meta", {}), sort_keys=True))
    lines.append('  "lanes": {')
    names = sorted(man["lanes"])
    for i, name in enumerate(names):
        lane = man["lanes"][name]
        lines.append("    %s: {" % json.dumps(name))
        for key in ("budget", "seconds", "coverage"):
            lines.append("      %s: %s," % (json.dumps(key), json.dumps(lane[key])))
        lines.append('      "coverage_by_language": %s,'
                     % json.dumps(lane["coverage_by_language"], sort_keys=True))
        lines.append('      "tests": [')
        tl = sorted(lane["tests"], key=lambda t: t["id"])
        for j, t in enumerate(tl):
            lines.append("        %s%s" % (json.dumps(t, sort_keys=True), "," if j < len(tl) - 1 else ""))
        lines.append("      ]")
        lines.append("    }%s" % ("," if i < len(names) - 1 else ""))
    lines.append("  }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def loads(text):
    return json.loads(text)


def check(man, tests=None, excluded=(), budgets=None):
    """Problems with a manifest as a list of strings (empty means fine).

    The static manifest test: every id exists in ``tests`` (when given), planned
    time within the lane's budget, no excluded test, every pin has a reason, no
    duplicate ids.
    """
    problems = []
    excluded = set(excluded)
    for name, lane in sorted(man.get("lanes", {}).items()):
        budget = (budgets or {}).get(name, lane.get("budget"))
        seen = set()
        total = 0.0
        for t in lane["tests"]:
            tid = t["id"]
            total += t["seconds"]
            if tid in seen:
                problems.append("%s: duplicate %s" % (name, tid))
            seen.add(tid)
            if tests is not None and tid not in tests:
                problems.append("%s: unknown test %s" % (name, tid))
            if tid in excluded:
                problems.append("%s: excluded test %s" % (name, tid))
            reason = t.get("reason") or ""
            if not reason:
                problems.append("%s: %s has no reason" % (name, tid))
            elif reason.startswith(PIN_PREFIX.strip()) and not reason[len(PIN_PREFIX):].strip():
                problems.append("%s: pin %s has no reason text" % (name, tid))
        if budget is not None and total > budget + 1e-6:
            problems.append("%s: planned %.1f s exceeds the %.1f s budget" % (name, total, budget))
    return problems


def evict(tests, man, lane, evicted, budget=None, **kwargs):
    """Replace evicted tests by the next pick; nothing else moves.

    Returns the new Result for ``lane``. The evicted ids join the exclusions. Pins
    cannot be evicted this way (remove the pin first).
    """
    evicted = set(evicted)
    entries = man["lanes"][lane]["tests"]
    keep = [(t["id"], t["reason"]) for t in sorted(entries, key=lambda t: t["id"])
            if t["id"] not in evicted and not t["reason"].startswith(PIN_PREFIX.strip())]
    pins = {t["id"]: t["reason"][len(PIN_PREFIX):] for t in entries
            if t["reason"].startswith(PIN_PREFIX.strip()) and t["id"] not in evicted}
    excl = set(kwargs.pop("excluded", ())) | evicted
    b = man["lanes"][lane]["budget"] if budget is None else budget
    # retained picks keep their place; the freed budget is spent by greedy only
    kwargs.setdefault("second_pass", True)
    return pick(tests, b, pins=pins, excluded=excl, keep=keep, **kwargs)


def rename(man, mapping):
    """Follow renamed tests: {old id: new id}. Returns a new manifest."""
    out = json.loads(json.dumps(man))
    for lane in out["lanes"].values():
        for t in lane["tests"]:
            t["id"] = mapping.get(t["id"], t["id"])
        lane["tests"].sort(key=lambda t: t["id"])
    return out
