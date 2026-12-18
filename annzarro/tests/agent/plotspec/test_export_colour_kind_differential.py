"""Seeded differential test: the export adapter's numerical-or-categorical call on a text colour against the page's own ``inferValueType``.

The page decides on the present values of the colour column (static/js/utils/array-stats.js ``inferValueType``: a stride of
``max(1, floor(n / 4000))``, at most 1,000 present values, booleans 80% or more: categorical, ``parseFloat`` not NaN for 80% or more:
numerical). The adapter (adapters/page.py ``_numeric``) mirrors the rule; a text colour that the page reads as numbers is the named stop
``TextColourReadAsNumbers`` (what the page draws of the strings is not computed here). This test runs the REAL module under node on generated
columns and demands, for each column: the page says categorical and the adapter returns False, or the page says numerical and the adapter
stops by that name (or, for a column of numbers and None with no text, returns True). Never a different verdict.

Seed 20261216 (``random.Random``), fixed so a failure repeats. The columns, generated in groups:
  * ``token``: 110 columns of random tokens (numbers in many spellings, numbers with a text suffix, JavaScript white space before a number,
    ``Infinity``, hex, exponents, digit separators, empty text, ``NaN`` as text, other scripts' digits, None, booleans);
  * ``edge``: the 79%, 80% and 81% boundary on 100 and 1,000 values, with the numeric part drawn from each spelling class;
  * ``stride``: 8,001 to 40,001 values with the sampled positions all numerical and the unsampled ones all text (and the reverse), so a wrong
    stride or a wrong sample size flips the verdict;
  * ``bool``: booleans, "true"/"false" text, and booleans mixed with numbers at the 79/80/81% boundary;
  * ``missing``: columns that are mostly None around a numerical or a text rest (the page counts present values only);
  * ``mixed``: 120 columns with random class weights.
Columns of no text and no boolean are numbers and None (the adapter's numerical path, JS agrees); a column with no present value is left out (the
adapter has called an all-missing column numerical since before this test: noted in the report, not asserted here).
"""
import json
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.adapters import page as P

SEED = 20261216
REPO = Path(__file__).resolve().parents[4]
MODULE = REPO / "static" / "js" / "utils" / "array-stats.js"

NUMERIC = ["12.5", "-3", "7", "0", "1e5", "1E-3", ".5", "5.", "+7", "-.5e2", "00012", "3.14159", "1e400", "-0", "12abc", "3 apples", "0x1F", "1_000",
           "1,5", "1e", "1e+", "Infinity", "-Infinity", "+Infinity", "Infinityx", " 12", "\t12", "\n5x", " 12", " 7", "　3", "﻿3",
           " 4", "1.5.5", "2-3"]
TEXT = ["", " ", "abc", "n/a", "NaN", "nan", "infinity", "INF", "e5", ".", "-", "+", "--5", "x12", "١٢", "᠎3", "​3", "true", "false",
        "group_a", "T", "\U0001F600", "(5)", "$5", "\\u0035"]


def _token_column(rng, n):
    pool = rng.sample(NUMERIC, rng.randint(1, 8)) + rng.sample(TEXT, rng.randint(0, 6))
    extras = [None, True, False, 3, 2.5] if rng.random() < 0.4 else [None]
    extras += [float("nan")] if rng.random() < 0.5 else []          # a float NaN is missing for the page (the server sends null)
    return [rng.choice(pool + extras) for _ in range(n)]


def _fraction_column(rng, n, numeric_count, numeric_pool, text_pool):
    values = [rng.choice(numeric_pool) for _ in range(numeric_count)] + [rng.choice(text_pool) for _ in range(n - numeric_count)]
    rng.shuffle(values)
    return values


def _stride_column(rng, n, sampled_numeric):
    step = max(1, n // 4000)
    good, bad = rng.choice(NUMERIC[:12]), rng.choice(TEXT[2:])
    return [(good if (i % step == 0) == sampled_numeric else bad) for i in range(n)]


def columns():
    rng = random.Random(SEED)
    out = []
    for _ in range(110):
        out.append(("token", _token_column(rng, rng.choice([1, 2, 3, 5, 10, 50, 100, 999, 1000, 1001, 2500]))))
    for n in (100, 1000):
        for per_cent in (79, 80, 81):
            for pool in (NUMERIC[:12], NUMERIC[12:], NUMERIC[24:], ["1"]):
                out.append(("edge", _fraction_column(rng, n, n * per_cent // 100, pool, rng.sample(TEXT, 6))))
    for n in (8001, 12000, 12001, 40000, 40001):
        for sampled_numeric in (True, False):
            out.append(("stride", _stride_column(rng, n, sampled_numeric)))
        out.append(("stride", _fraction_column(rng, n, n * 81 // 100, NUMERIC[:12], TEXT[2:])))
        out.append(("stride", _fraction_column(rng, n, n * 79 // 100, NUMERIC[:12], TEXT[2:])))
    for per_cent in (79, 80, 81):
        for n in (100, 1000):
            out.append(("bool", [True if i < n * per_cent // 100 else rng.choice([3, 4.5, "x", None]) for i in range(n)]))
            out.append(("bool", [rng.choice([True, False]) if i < n * per_cent // 100 else rng.choice(["7", "q"]) for i in range(n)]))
            out.append(("bool", [3 if i < n * per_cent // 100 else rng.choice([True, False]) for i in range(n)]))
    out.append(("bool", ["true", "false"] * 50))
    out.append(("bool", [True, False] * 50))
    out.append(("bool", [1, 0, 1, 1, 0, True]))
    for _ in range(30):
        n = rng.choice([100, 1000, 5000])
        rest = _fraction_column(rng, n, n * rng.choice([79, 80, 81, 100, 0]) // 100, NUMERIC, TEXT)
        out.append(("missing", [None if rng.random() < rng.choice([0.5, 0.9, 0.99]) else v for v in rest]))
    for _ in range(120):
        n = rng.choice([1, 2, 5, 20, 100, 1000, 1500, 4500])
        weights = [rng.random() for _ in range(5)]
        classes = [NUMERIC, TEXT, [None], [True, False], [1, 2.5, -4]]
        out.append(("mixed", [rng.choice(rng.choices(classes, weights)[0]) for _ in range(n)]))
    return [(kind, col) for kind, col in out if any(v is not None and v == v for v in col)]


NODE_SCRIPT = """
import fs from 'node:fs';
const { inferValueType } = await import(process.argv[2]);
const columns = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
fs.writeFileSync(process.argv[4], JSON.stringify(columns.map(c => inferValueType(c))));
"""


def page_kinds(tmp_path, cols):
    node = shutil.which("node")
    assert node is not None, "node is not on PATH; the page's own rule cannot be run (install Node.js 22+ rather than skipping this test)"
    (tmp_path / "run.mjs").write_text(NODE_SCRIPT, encoding="utf-8")
    sent = [[None if isinstance(v, float) and v != v else v for v in col] for col in cols]            # JSON has no NaN: the server sends null
    (tmp_path / "cols.json").write_text(json.dumps(sent), encoding="utf-8")
    done = subprocess.run([node, str(tmp_path / "run.mjs"), MODULE.as_uri(), str(tmp_path / "cols.json"), str(tmp_path / "kinds.json")],
                          capture_output=True, text=True, timeout=120, cwd=REPO)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads((tmp_path / "kinds.json").read_text(encoding="utf-8"))


def adapter_verdict(col):
    """'categorical' (False), 'stop' (TextColourReadAsNumbers) or 'numbers' (True: no text, no boolean)."""
    array = np.array(col, dtype=object)
    try:
        return "numbers" if P._numeric(array) else "categorical"
    except P.TextColourReadAsNumbers:
        return "stop"


def test_the_adapter_agrees_with_the_pages_own_rule_or_stops_by_name(tmp_path):
    cols = columns()
    assert len(cols) >= 300, len(cols)
    page = page_kinds(tmp_path, [c for _, c in cols])
    assert len(page) == len(cols)
    counts = {"agree-categorical": 0, "agree-numbers": 0, "stop": 0}
    wrong = []
    for (kind, col), want in zip(cols, page):
        got = adapter_verdict(col)
        if want == "categorical" and got == "categorical":
            counts["agree-categorical"] += 1
        elif want == "numerical" and got == "numbers":
            counts["agree-numbers"] += 1
        elif want == "numerical" and got == "stop":
            counts["stop"] += 1
        else:
            wrong.append((kind, len(col), want, got, [v for v in col[:6]]))
    assert wrong == [], (len(wrong), wrong[:8])
    print("differential: %d columns, seed %d, %s" % (len(cols), SEED, counts))
    assert counts["agree-categorical"] >= 60 and counts["stop"] >= 60, counts


@pytest.mark.parametrize("text,parses", [("12abc", True), ("  7", True), ("Infinity", True), ("-Infinity", True), ("infinity", False), ("0x1F", True),
                                         (".5", True), (".", False), ("1e", True), ("e5", False), ("", False), ("​3", False), (" 3", True),
                                         ("١", False), ("+", False), ("NaN", False)])
def test_the_text_rule_as_javascript_parsefloat_reads_it(text, parses):
    assert P._parses(text) is parses
