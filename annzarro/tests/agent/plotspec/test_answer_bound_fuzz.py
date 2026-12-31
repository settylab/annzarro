"""The bound of the final boundary (``answer._finish``), fuzzed with ``random.Random(SEED)`` (hypothesis is not installed): ``CASES`` answers per
run, each a dict with huge lists and objects at the specification's keys and at extra keys, long strings, deep nesting and many errors.
Whatever the input: no exception, ``_size`` of the result at most ``MAX_ANSWER_BYTES``, and the errors counted (listed, or in ``errors_total``).
Rerun one case: ``SEED`` and the case's index are in the failure message. Synthetic data only."""
import random

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, _finish

SEED = 20261216
CASES = 500


def blob(rng, depth=0):
    kind = rng.random()
    if depth > 2 or kind < 0.3:
        return rng.choice(["x" * rng.choice([5, 400, 5000] + [70000] * (depth == 0 and kind < 0.1)), rng.random(), rng.randrange(10 ** 6), None, True])
    width = [[0, 3, 60, 300], [0, 3, 8, 20], [0, 2, 3]][depth]
    if kind < 0.65:
        return [blob(rng, depth + 1) for _ in range(rng.choice(width))]
    return {f"k{i}": blob(rng, depth + 1) for i in range(rng.choice(width))}


def deep(rng):
    out = "leaf"
    for _ in range(rng.choice([50, 400, 3000])):
        out = [out] if rng.random() < 0.5 else {"d": out}
    return out


def error(rng, i):
    f = {"level": "error", "code": f"c{rng.randrange(5)}", "panel": rng.choice([None, "p"]), "path": f"/a/{i}", "message": "m" * rng.choice([5, 400])}
    if rng.random() < 0.5:
        f["value"] = "v" * 400
        f["allowed"] = ["a"] * rng.choice([1, 200])
    return f


def make(rng):
    answer = {k: blob(rng) for k in rng.sample(["set", "dataset", "nodes", "rules", "graph", "order", "cycles", "panels", "view", "numbers", "extra", "other"],
                                               rng.randrange(0, 12))}
    if rng.random() < 0.5:
        answer["view"] = {"subset": {k: blob(rng) for k in ("where", "balance", "part", "n", "other")}}
    if rng.random() < 0.15:
        answer[rng.choice(["extra", "view", "nodes"])] = deep(rng)
    n_errors = rng.choice([0, 1, 50, 800, 3000])
    findings = [error(rng, i) for i in range(n_errors)] + [{"level": rng.choice(["warning", "note"]), "code": "w", "message": "m" * 400} for _ in range(rng.choice([0, 200]))]
    rng.shuffle(findings)
    answer["findings"] = findings
    return answer, n_errors


def test_whatever_the_answer_holds_the_bound_holds_and_the_errors_are_counted():
    rng = random.Random(SEED)
    for index in range(CASES):
        answer, n_errors = make(rng)
        where = f"seed {SEED}, case {index}"
        try:
            done = _finish(answer)
        except Exception as error_:                                   # nothing may be raised
            pytest.fail(f"{where}: {type(error_).__name__}: {str(error_)[:200]}")
        assert answer_module._size(done) <= MAX_ANSWER_BYTES, where
        listed = sum(1 for f in done["findings"] if f.get("level") == "error")
        assert (listed == n_errors) or (done.get("errors_total") == n_errors and listed <= n_errors) or (
            done.get("errors_total") == n_errors and any(f["code"] == "errors_not_listed" for f in done["findings"])), (where, listed, n_errors)
        assert n_errors == 0 or listed > 0 or done.get("errors_total") == n_errors, where


def test_a_redactor_is_applied_after_the_cut_and_what_it_grows_is_cut_again():
    """The hook: cut -> redact -> re-measure -> re-cut; a redactor that fails gives the minimal answer, never the unredacted one."""
    answer = {"set": {"name": "s"}, "findings": [], "extra": ["y" * 300] * 800}

    def grow(a):
        a = dict(a)
        a["pad"] = "p" * (MAX_ANSWER_BYTES - 100)
        return a
    done = _finish(dict(answer), redact=grow)
    assert answer_module._size(done) <= MAX_ANSWER_BYTES

    def boom(a):
        raise RuntimeError("x")
    failed = _finish(dict(answer), redact=boom)
    assert failed["status"] == "truncated" and "extra" not in failed

