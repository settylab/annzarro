"""The L1 picker (annzarro/tests/layers/pick.py) on synthetic universes."""
import itertools
import math
import os
import random
import subprocess
import sys

import pytest

from annzarro.tests.layers import pick as P

T = P.Test


def lines(*names):
    return frozenset("js:f.js:%s" % n for n in names)


def universe(spec):
    """{id: (file, cost, [line names])}"""
    return {t: T(f, c, lines(*ls)) for t, (f, c, ls) in spec.items()}


def total_weight(tests, ids, weights=None):
    cov = set()
    for t in ids:
        cov |= tests[t].cover
    weights = weights or {}
    return sum(weights.get(u, 1) for u in cov)


def brute_best(tests, budget, weights=None, open_cost=None):
    open_cost = open_cost or {}
    ids = sorted(tests)
    best = 0
    for r in range(len(ids) + 1):
        for combo in itertools.combinations(ids, r):
            files = {tests[t].file for t in combo}
            cost = sum(tests[t].cost for t in combo) + sum(open_cost.get(f, 0) for f in files)
            if cost <= budget + 1e-9:
                best = max(best, total_weight(tests, combo, weights))
    return best


# ---- known optimal small cases ---------------------------------------------------

def test_picks_the_best_ratio_first():
    tests = universe({
        "a": ("f1", 1, ["1", "2", "3", "4"]),
        "b": ("f2", 1, ["5"]),
        "c": ("f3", 4, ["1", "2", "3", "4", "5"]),
    })
    r = P.pick(tests, 2, second_pass=False)
    assert r.ids == ["a", "b"]
    assert r.coverage == 1.0
    assert r.seconds == 2.0


def test_known_optimum_small_cases_match_brute_force():
    cases = [
        (universe({"a": ("f", 4, ["1", "2", "3"]), "b": ("f", 4, ["3", "4", "5"]),
                   "c": ("f", 2, ["1", "5"]), "d": ("f", 2, ["2", "4"])}), 4),
        (universe({"a": ("f", 2, ["1", "2"]), "b": ("f", 2, ["3", "4"]),
                   "c": ("f", 2, ["5", "6"]), "d": ("f", 3, ["1", "3", "5"])}), 6),
    ]
    for tests, budget in cases:
        r = P.pick(tests, budget, second_pass=False)
        assert total_weight(tests, r.ids) == brute_best(tests, budget)


def test_guard_keeps_the_single_big_test_over_cheap_ratio_winners():
    # greedy by ratio takes the cheap 2-line test and cannot afford the 100-line one
    big = ["b%d" % i for i in range(100)]
    tests = universe({"small": ("f1", 1, ["s1", "s2"]), "big": ("f2", 10, big)})
    r = P.pick(tests, 10, second_pass=False)
    assert r.ids == ["big"]
    assert r.coverage > 0.98


def test_guard_ties_keep_the_greedy_result():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("f", 1, ["2"])})
    r = P.pick(tests, 1, second_pass=False)
    assert r.ids == ["a"]
    assert all(p.reason == "greedy" for p in r.picks)


@pytest.mark.parametrize("seed", range(12))
def test_random_small_universes_stay_within_the_greedy_bound(seed):
    rng = random.Random(seed)
    names = [str(i) for i in range(14)]
    tests = universe({
        "t%02d" % i: ("f%d" % i, rng.choice([1, 2, 3, 4, 5]),
                      rng.sample(names, rng.randint(1, 6)))
        for i in range(9)})
    budget = rng.choice([4, 6, 9])
    r = P.pick(tests, budget, second_pass=False)
    opt = brute_best(tests, budget)
    got = total_weight(tests, r.ids)
    # greedy plus the best-single guard guarantees (1 - 1/e) / 2 of the optimum
    assert got >= 0.316 * opt
    assert r.seconds <= budget


# ---- budget edges -----------------------------------------------------------------

def test_exact_fit_is_allowed_and_one_millisecond_over_is_not():
    tests = universe({"a": ("f", 2.0, ["1"]), "b": ("g", 2.001, ["2"])})
    assert P.pick(tests, 2.0, second_pass=False).ids == ["a"]
    assert P.pick(tests, 1.999, second_pass=False).ids == []
    assert P.pick(tests, 4.0, second_pass=False).ids == ["a"]       # 4.001 needed for both
    assert sorted(P.pick(tests, 4.001, second_pass=False).ids) == ["a", "b"]


def test_budget_is_never_exceeded_and_zero_budget_picks_nothing():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("f", 1, ["2"])})
    assert P.pick(tests, 0).ids == []
    for b in (0.5, 1, 1.5, 2, 3):
        assert P.pick(tests, b, fill=True).seconds <= b + 1e-9


def test_a_test_that_does_not_fit_is_skipped_but_smaller_ones_still_are_taken():
    tests = universe({"huge": ("f", 50, ["1", "2", "3", "4"]),
                      "tiny": ("g", 1, ["5"])})
    r = P.pick(tests, 5)
    assert r.ids == ["tiny"]


def test_a_test_that_fits_only_after_its_file_is_opened_by_another_pick():
    # y costs 5 alone (open 4 + 1) but 1 once x opened f; budget 6 = x (5) + y (1)
    tests = universe({"x": ("f", 1, ["1", "2", "3"]), "y": ("f", 1, ["4"])})
    r = P.pick(tests, 6, open_cost={"f": 4}, second_pass=False)
    assert sorted(r.ids) == ["x", "y"]
    assert r.seconds == 6.0


# ---- file open cost ---------------------------------------------------------------

def test_open_cost_is_charged_once_per_file():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("f", 1, ["2"]), "c": ("g", 1, ["3"])})
    r = P.pick(tests, 100, open_cost={"f": 10, "g": 10}, second_pass=False)
    assert r.seconds == 3 + 20
    charged = {p.id: p.seconds for p in r.picks}
    assert sorted(charged.values()) == [1.0, 1.0, 11.0] or sorted(charged.values()) == [1.0, 11.0, 11.0]
    assert sum(charged.values()) == 23.0


def test_open_cost_steers_toward_an_already_open_file():
    # the 2-line test in an open file beats the 3-line test that needs a file opened
    tests = universe({"p": ("f", 1, ["1"]), "q": ("f", 1, ["2", "3"]),
                      "r": ("g", 1, ["4", "5", "6"])})
    r = P.pick(tests, 3, open_cost={"f": 1, "g": 5}, second_pass=False)
    assert sorted(r.ids) == ["p", "q"]


# ---- pins and exclusions ----------------------------------------------------------

def test_pins_come_first_with_their_reason_and_are_charged_first():
    tests = universe({"hyg": ("f", 3, ["1"]), "a": ("g", 1, ["2"]), "b": ("h", 1, ["3"])})
    r = P.pick(tests, 4, pins={"hyg": "hygiene"}, second_pass=False)
    assert r.ids[0] == "hyg"
    assert r.reasons()["hyg"] == "pin: hygiene"
    assert r.seconds <= 4.0
    assert len(r.ids) == 2


def test_pins_over_budget_raise():
    tests = universe({"hyg": ("f", 3, ["1"])})
    with pytest.raises(P.PinsExceedBudget):
        P.pick(tests, 2, pins={"hyg": "x"})


def test_unknown_pin_raises():
    with pytest.raises(P.UnknownTest):
        P.pick(universe({"a": ("f", 1, ["1"])}), 5, pins={"nope": "x"})


def test_pinned_lines_are_not_paid_for_twice():
    tests = universe({"pin": ("f", 1, ["1", "2"]), "dup": ("g", 1, ["1", "2"]),
                      "new": ("h", 1, ["3"])})
    r = P.pick(tests, 2, pins={"pin": "r"}, second_pass=False)
    assert sorted(r.ids) == ["new", "pin"]


def test_excluded_tests_are_never_picked_even_in_fill():
    tests = universe({"a": ("f", 1, ["1"]), "flaky": ("f", 1, ["1", "2", "3"])})
    r = P.pick(tests, 100, excluded={"flaky"}, fill=True)
    assert "flaky" not in r.ids
    assert r.ids == ["a"]


# ---- weights ----------------------------------------------------------------------

def test_line_weight_factors():
    assert P.line_weight() == 1.0
    assert P.line_weight(node_covered=True) == 0.25
    assert P.line_weight(churn_commits=5) == 1.5
    assert P.line_weight(churn_commits=50) == 2.0
    assert P.line_weight(node_covered=True, churn_commits=10) == 0.5
    assert P.line_weight(churn_commits=-3) == 1.0


def test_node_covered_lines_weigh_less_so_browser_only_lines_win():
    tests = universe({"dom": ("f", 1, ["d1", "d2"]), "pure": ("g", 1, ["p1", "p2", "p3"])})
    weights = {u: P.line_weight(node_covered=True) for u in lines("p1", "p2", "p3")}
    r = P.pick(tests, 1, weights=weights, second_pass=False)
    assert r.ids == ["dom"]
    r0 = P.pick(tests, 1, second_pass=False)
    assert r0.ids == ["pure"]


def test_churn_weight_pulls_the_pick_toward_changed_files():
    tests = universe({"old": ("f", 1, ["1", "2"]), "hot": ("g", 1, ["3", "4"])})
    weights = {u: P.line_weight(churn_commits=10) for u in lines("3", "4")}
    assert P.pick(tests, 1, weights=weights, second_pass=False).ids == ["hot"]


# ---- second pass and fill ---------------------------------------------------------

def test_second_pass_adds_a_second_cover_at_half_weight_only_after_first_cover_is_done():
    tests = universe({"a": ("f", 1, ["1", "2"]), "b": ("g", 1, ["1", "2"]),
                      "c": ("h", 1, ["3"])})
    r = P.pick(tests, 3)
    reasons = r.reasons()
    assert reasons["c"] == "greedy"
    assert {reasons["a"], reasons["b"]} == {"greedy", "second"}
    assert r.seconds == 3.0
    assert P.pick(tests, 3, second_pass=False).ids.count("b") + P.pick(tests, 3, second_pass=False).ids.count("a") == 1


def test_second_pass_prefers_lines_covered_once_over_lines_covered_twice():
    tests = universe({"a": ("f", 1, ["1", "2", "3"]), "b": ("g", 1, ["1"]),
                      "c": ("h", 1, ["2", "3"]), "d": ("i", 1, ["1", "2", "3"])})
    r = P.pick(tests, 2)
    assert r.ids[0] in ("a", "d")
    # the second pick is the one with the most single-covered weight left
    assert r.reasons()[r.ids[1]] == "second"


def test_fill_takes_the_cheapest_first_and_only_with_room():
    tests = universe({"a": ("f", 1, ["1", "2"]), "z1": ("g", 5, ["1"]), "z2": ("h", 0.5, ["1"]),
                      "z3": ("i", 0.7, ["1"])})
    r = P.pick(tests, 2.3, fill=True, second_pass=False)
    assert r.ids == ["a", "z2", "z3"]
    assert [r.reasons()[t] for t in r.ids] == ["greedy", "fill", "fill"]
    assert r.seconds == 2.2
    assert P.pick(tests, 2.3, second_pass=False).ids == ["a"]


def test_fill_uses_marginal_cost_including_open_cost():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("f", 1, ["1"]), "c": ("g", 0.5, ["1"])})
    r = P.pick(tests, 3, open_cost={"f": 1, "g": 5}, fill=True, second_pass=False)
    assert sorted(r.ids) == ["a", "b"]
    assert r.seconds == 3.0


# ---- ties and determinism ---------------------------------------------------------

def test_ties_break_by_node_id():
    tests = universe({"b": ("f", 1, ["1"]), "a": ("f", 1, ["1"])})
    assert P.pick(tests, 1, second_pass=False).ids == ["a"]


def test_input_order_does_not_change_the_result():
    spec = {"t%d" % i: ("f%d" % (i % 4), 1 + (i % 3), [str(j) for j in range(i % 7, i % 7 + 4)])
            for i in range(30)}
    base = P.pick(universe(spec), 14, open_cost={"f0": 1, "f1": 2}, fill=True)
    for seed in range(5):
        keys = list(spec)
        random.Random(seed).shuffle(keys)
        shuffled = {k: spec[k] for k in keys}
        r = P.pick(universe(shuffled), 14, open_cost={"f0": 1, "f1": 2}, fill=True)
        assert r.picks == base.picks


def test_same_text_under_different_hash_seeds():
    code = """
import sys; sys.path.insert(0, ROOT)
from annzarro.tests.layers import pick as P
T = P.Test
tests = {"t%d" % i: T("f%d" % (i % 5), 1 + (i % 3),
                      frozenset("js:x:%d" % ((i * 7 + j) % 23) for j in range(5)))
         for i in range(40)}
r = P.pick(tests, 12, open_cost={"f1": 2}, fill=True)
print(P.dumps(P.manifest({"browser": r})))
""".replace("ROOT", repr(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))))
    outs = set()
    for seed in ("0", "1", "123", "999"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        outs.add(subprocess.check_output([sys.executable, "-c", code], env=env, text=True, encoding="utf-8"))
    assert len(outs) == 1


# ---- manifest, check, curve, evict, rename ----------------------------------------

def _two_lane(tests):
    return P.manifest({"browser": P.pick(tests, 5, pins={"a": "smoke"}),
                       "python": P.pick(tests, 5, fill=True)}, meta={"map": "abc"})


def test_manifest_text_has_one_test_per_line_sorted_and_round_trips():
    tests = universe({"b": ("f", 1, ["1"]), "a": ("g", 1, ["2"]), "c": ("h", 1, ["3"])})
    text = P.dumps(_two_lane(tests))
    assert P.loads(text) == P.loads(P.dumps(P.loads(text)))
    ids = [l for l in text.splitlines() if l.strip().startswith('{"id"')]
    assert len(ids) == 6
    assert ids[:3] == sorted(ids[:3])
    assert text.endswith("}\n")


def test_check_accepts_a_good_manifest_and_flags_each_defect():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("g", 2, ["2"])})
    man = _two_lane(tests)
    assert P.check(man, tests) == []
    assert P.check(man, tests, budgets={"browser": 0.5})  # over budget
    assert any("unknown" in p for p in P.check(man, {"a": tests["a"]}))
    assert any("excluded" in p for p in P.check(man, tests, excluded={"b"}))
    man["lanes"]["browser"]["tests"][0]["reason"] = ""
    assert any("no reason" in p for p in P.check(man, tests))
    man["lanes"]["browser"]["tests"][0]["reason"] = "pin: "
    assert any("pin" in p and "no reason text" in p for p in P.check(man, tests))
    man["lanes"]["browser"]["tests"].append(dict(man["lanes"]["browser"]["tests"][0]))
    assert any("duplicate" in p for p in P.check(man, tests))


def test_curve_reports_coverage_per_budget_and_ends_at_full_when_budget_is_ample():
    tests = universe({"a": ("f", 1, ["1", "2"]), "b": ("g", 2, ["3"]), "c": ("h", 3, ["4"])})
    c = P.curve(tests, [0, 1, 3, 6], second_pass=False)
    assert [x[0] for x in c] == [0, 1, 3, 6]
    assert c[0][2] == 0.0
    assert c[-1][2] == 1.0
    assert all(x[1] <= x[0] for x in c)


def test_evict_replaces_one_test_and_moves_nothing_else():
    tests = universe({"a": ("f", 1, ["1", "2", "3"]), "b": ("g", 1, ["4", "5"]),
                      "c": ("h", 1, ["6"]), "d": ("i", 1, ["4"]), "e": ("j", 1, ["7"])})
    man = P.manifest({"browser": P.pick(tests, 3, second_pass=False)})
    before = {t["id"]: t for t in man["lanes"]["browser"]["tests"]}
    assert sorted(before) == ["a", "b", "c"]
    r = P.evict(tests, man, "browser", ["b"], second_pass=False)
    assert "b" not in r.ids
    assert set(r.ids) - {"b"} >= {"a", "c"}
    assert len(r.ids) == 3
    # the replacement is the next best, not a reshuffle
    assert set(r.ids) == {"a", "c", "d"} or set(r.ids) == {"a", "c", "e"}


def test_evict_keeps_pins_and_does_not_evict_them_by_accident():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("g", 1, ["2"]), "c": ("h", 1, ["3"])})
    man = P.manifest({"browser": P.pick(tests, 2, pins={"a": "smoke"}, second_pass=False)})
    r = P.evict(tests, man, "browser", ["b", "c"], second_pass=False)
    assert "a" in r.ids and r.reasons()["a"] == "pin: smoke"
    assert "b" not in r.ids and "c" not in r.ids


def test_rename_follows_moved_tests_and_keeps_sorted_order():
    tests = universe({"a": ("f", 1, ["1"]), "b": ("g", 1, ["2"])})
    man = P.manifest({"browser": P.pick(tests, 5)})
    out = P.rename(man, {"a": "z"})
    assert [t["id"] for t in out["lanes"]["browser"]["tests"]] == ["b", "z"]
    assert [t["id"] for t in man["lanes"]["browser"]["tests"]] == ["a", "b"]


def test_coverage_numbers_by_language():
    tests = {"a": T("f", 1, frozenset(["js:x:1", "js:x:2"])),
             "b": T("g", 1, frozenset(["py:y:1"])),
             "c": T("h", 1, frozenset(["py:y:2", "py:y:3"]))}
    r = P.pick(tests, 1, second_pass=False)
    assert r.ids == ["a"]
    assert r.by_language == {"js": 1.0, "py": 0.0}
    assert r.covered_lines == 2 and r.universe_lines == 5
    assert abs(r.coverage - 0.4) < 1e-9


def test_empty_universe_and_tests_without_lines():
    assert P.pick({}, 10).ids == []
    r = P.pick({"a": T("f", 1, frozenset())}, 10, fill=True)
    assert r.ids == ["a"] and r.coverage == 1.0


def test_a_realistic_size_universe_picks_quickly_and_within_budget():
    import time
    rng = random.Random(7)
    tests = {"t%05d" % i: T("f%03d" % (i % 300), rng.uniform(0.05, 20),
                            frozenset("py:m:%d" % rng.randrange(20000) for _ in range(120)))
             for i in range(4000)}
    t0 = time.monotonic()
    r = P.pick(tests, 1200, open_cost={"f%03d" % k: 3 for k in range(0, 300, 7)}, fill=True)
    assert r.seconds <= 1200
    assert r.coverage > 0.5
    assert time.monotonic() - t0 < 30     # generous: it takes about a second


def _random_universe(rng, n=120):
    files = ["f%d.py" % i for i in range(12)]
    tests = {}
    for i in range(n):
        cost = rng.choice([0.002, 0.005, 0.01, 0.5, 1, 3, 8, 20])
        cover = frozenset("py:m.py:%d" % rng.randrange(80) for _ in range(rng.randrange(0, 9)))
        tests["t%03d" % i] = T(rng.choice(files), cost, cover)
    weights = {u: rng.choice([0.25, 1, 4]) for t in tests.values() for u in t.cover}
    return tests, weights, {f: rng.choice([0, 0.5, 3]) for f in files}


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("fill,second_pass,crumbs", [(True, False, 0), (True, False, 5), (False, True, 0), (True, True, 2)])
def test_more_budget_never_picks_fewer_tests_or_covers_less(seed, fill, second_pass, crumbs):
    """Found 2026-12-02: on the real Python lane 750 s picked 1,660 tests and 800 s picked 1,637 (a late expensive greedy
    pick crowded out hundreds of cheap ones), and 800/900/1,000 s gave 3,163/2,546/6,441. The plan for a budget is a prefix
    of one sequence, so it can only grow."""
    rng = random.Random(seed)
    tests, weights, opens = _random_universe(rng)
    tests["t000"] = tests["t000"]._replace(cost=0.5)
    opens = dict(opens, **{tests["t000"].file: 0.5})
    pins = {"t000": "pinned"}
    prev_ids, prev_cov = set(), 0.0
    for budget in [x / 2.0 for x in range(0, 400, 7)]:
        r = P.pick_prefix(tests, budget, weights=weights, open_cost=opens, pins=pins, fill=fill, second_pass=second_pass,
                          crumb_seconds=crumbs) if budget > 8 else None
        if r is None:
            continue
        ids = set(r.ids)
        assert prev_ids <= ids, "budget %s dropped %s" % (budget, sorted(prev_ids - ids)[:3])
        assert r.coverage >= prev_cov - 1e-12
        assert r.seconds <= budget + 1e-9
        prev_ids, prev_cov = ids, r.coverage


def test_the_prefix_pick_stops_at_the_first_test_that_does_not_fit_and_keeps_the_pins():
    tests = universe({"a": ("f", 5, ["x"]), "b": ("f", 5, ["y"]), "c": ("f", 1, ["z"])})
    r = P.pick_prefix(tests, 6, pins={"c": "pinned"})
    assert r.ids[0] == "c" and len(r.ids) == 2 and r.seconds <= 6
    with pytest.raises(P.PinsExceedBudget):
        P.pick_prefix(tests, 0.5, pins={"c": "pinned"})


def _cliff_universe():
    # one test that covers x for 20 s, many near-free ones: the greedy part needs 20 s (plus the open), the fill starts after
    spec = {"big": ("f", 20, ["x"])}
    for i in range(30):
        spec["small%02d" % i] = ("g", 0.1, ["s%02d" % i])
    return universe(spec)


def test_a_budget_within_five_percent_above_where_the_greedy_completes_is_flagged_with_safe_budgets():
    tests = _cliff_universe()
    full = P.pick_prefix(tests, 1000, fill=True, second_pass=False)
    end = full.greedy_end_seconds
    assert 20 <= end < 24
    for budget, flagged in ((end * 0.5, True), (end, True), (end * 1.04, True), (end * 1.06, False), (end * 3, False)):
        r = P.pick_prefix(tests, budget, fill=True, second_pass=False)
        msg = P.cliff_problem(r)
        assert bool(msg) == flagged, (budget, msg)
        if msg:
            assert "Safe budgets" in msg and str(int(math.ceil(end * 1.05 / 10.0) * 10)) in msg


def test_gate_l1_pick_refuses_a_python_budget_inside_the_cliff_unless_told_to():
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts", "gate.py"), encoding="utf-8").read()
    assert "pk.cliff_problem(r)" in src and "--allow-cliff" in src and "REFUSED" in src
