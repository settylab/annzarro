"""Differential test of the export's stored-subset check against the page's own code (static/js/utils/subset.js, run under node).

For each of a fixed, seeded set of subsets (>= 300; mixes of ``n``, ``seed``, ``balance`` and ``part``, each from a pool of valid values and of the
forms the page or the server refuses: strings, bools, 3000.5, whole floats such as 3000.0, huge ints, +-1e400 (JSON.parse reads it as Infinity),
list and object marker strings, null, absent), the page's ``normalizeViewSubset(JSON.parse(text))`` says whether the page keeps the subset and
what it is. The adapter (``subset.rank@1``, with a recording stand-in for the reference) must then do one of two things, never a third:

* agree: it asks for the same effective subset (n, seed, balance or not, part), or
* stop by name: ``SubsetValueDropped`` (``PartRefused`` too when only the part is the fault).

It must stop whenever the page drops the subset (the page then shows the site's default, which the script cannot know) and whenever the server
refuses a subset the page keeps. The server side is the real ``core/subset.py:parse_spec`` run on the exact text the page sends
(``subsetParam``: ``JSON.stringify`` of the canonical spec, so an n near 2**62 is written as the rounded double), plus its one later refusal, a
part above 0 without an n (core/subset.py, the selection). The generated subsets also carry ``where`` (valid, malformed, no list), -0.0, over-long
specs; ``build._subset`` makes the step, and the non-object specs ("all", "auto", lists, numbers) are compared through it too. The seed
(20261216) fixes the generated cases. Skipped only when ``node`` is missing.
"""
import json
import pathlib
import random
import shutil
import subprocess

import numpy as np
import pytest

from annzarro.agent.plotspec.adapters import bins
from annzarro.agent.plotspec.build import _subset as build_subset
from annzarro.core.subset import SubsetError, parse_spec
from annzarro.tests.agent.plotspec.adapter_util import load, make_ctx, ref_module

ROOT = pathlib.Path(__file__).resolve().parents[4]
SUBSET_JS = ROOT / "static" / "js" / "utils" / "subset.js"
ABSENT = object()
SITE = {"subset_threshold": 1000, "subset_size": 500, "large_plot_points": 1_000_000}
BIG = {"n_obs": 5000}
SEED = 20261216
N_CELLS = 100

N_POOL = ["null", "-0.0", "1", "2", "100", "3000", "3000.0", "100.0", "1e3", "3000.5", "0", "-1", "-5", '"3000"', '"100"', "true", "false", str(2 ** 62),
          str(2 ** 62 + 1), str(2 ** 70), str(10 ** 400), "1e400", "-1e400", "1e300", '"<list of 1000>"', '"<object of 2>"', "[1]", "{}"]
SEED_POOL = ["0", "-0.0", "7", "7.0", "2147483648.0", str(2 ** 32 - 1), str(2 ** 32), str(2 ** 33), str(2 ** 64), "-1", "1.5", '"7"', "true", "null", "1e400",
             '"<list of 3>"', ABSENT]
BALANCE_POOL = [ABSENT, "null", '"population"', '""', "5", "true", "false", "{}", "[]", '[""]']
PART_POOL = [ABSENT, "-0.0", "null", "0", "1", "2", "1.0", "1.5", "-1", '"1"', "true", "1e400", str(2 ** 62), str(2 ** 62 - 256), str(2 ** 62 - 257), str(2 ** 70),
             "false", '""', "[]", "{}"]
VALUES_190 = "[" + ", ".join('"v%04d"' % i for i in range(190)) + "]"
WHERE_POOL = [ABSENT, "null", "[]", "{}", '"population"', '[{"col": "population", "op": "in", "values": ["a"]}]', '{"col": "population", "op": "in", "values": ["a"]}',
              '[{"col": "population", "op": "like", "value": "a"}]', '[{"any": []}]', '[{"op": "in", "values": ["a"]}]',
              '[{"col": "population", "op": "in", "values": %s}]' % VALUES_190]
#: whole specs that are no object (build's side: "all" is every cell, anything else the page drops)
NON_OBJECT = ['"all"', '"auto"', '"ALL"', "null", "[]", "[1, 2]", "5", "true", '""']


def subset_texts():
    """The generated subsets as JSON text, in a fixed order: one pool varied at a time, then seeded random mixes of all four."""
    def text(n, seed, balance, part, where=ABSENT):
        fields = [("n", n), ("seed", seed), ("balance", balance), ("part", part), ("where", where)]
        return "{" + ", ".join('"%s": %s' % (k, v) for k, v in fields if v is not ABSENT) + "}"

    out = [text(n, "0", ABSENT, ABSENT) for n in N_POOL]
    out += [text("100", s, ABSENT, ABSENT) for s in SEED_POOL] + [text("null", s, ABSENT, ABSENT) for s in SEED_POOL]
    for n in ("100", "null"):
        out += [text(n, "0", b, ABSENT) for b in BALANCE_POOL] + [text(n, "0", ABSENT, p) for p in PART_POOL]
    out += [text(n, "0", ABSENT, ABSENT, w) for n in ("100", "null") for w in WHERE_POOL]
    rng = random.Random(SEED)
    for _ in range(300):
        out.append(text(rng.choice(N_POOL), rng.choice(SEED_POOL), rng.choice(BALANCE_POOL), rng.choice(PART_POOL), rng.choice(WHERE_POOL)))
    return list(dict.fromkeys(out))


NODE_SCRIPT = """
import { normalizeViewSubset, subsetParam } from %s;
const texts = JSON.parse(await new Promise(r => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => r(s)); }));
console.log(JSON.stringify(texts.map(t => { const v = normalizeViewSubset(JSON.parse(t)); return v === undefined ? {dropped: true} : {kept: v, param: subsetParam(v)}; })));
"""


@pytest.fixture(scope="module")
def page_answers():
    if shutil.which("node") is None:
        pytest.skip("node is not installed: the page's subset.js cannot run")
    texts = subset_texts()
    script = NODE_SCRIPT % json.dumps(SUBSET_JS.as_uri())
    done = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(texts), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    answers = json.loads(done.stdout)
    assert len(answers) == len(texts)
    return list(zip(texts, answers))


def adapter_outcome(step):
    """('computed', (n, seed, balanced, part)) or ('stop', ExceptionName) from the adapter, with a recording stand-in for subset_rows."""
    seen = []

    def recording(n_obs, n, seed, eligible, part=0, balance=None):
        seen.append((n, seed, balance is not None, part))
        return np.arange(n_obs)

    module = load("bins")
    ctx = make_ctx(ref_module("bins"), aspects=["column"])
    try:
        module.ADAPTERS["subset.rank@1"](recording, np.zeros(N_CELLS), step, [np.arange(N_CELLS) % 3], ctx)
    except Exception as error:  # the named stops are the adapter's own exception classes
        return "stop", type(error).__name__
    if not seen:
        return "none", None            # a filter the export has no input for: no number is printed
    assert len(seen) == 1
    return "computed", seen[0]


def server_refuses(answer):
    """True when the server refuses what the page sends for this kept subset: the real ``parse_spec`` on the page's own text."""
    try:
        spec = parse_spec(answer["param"])
    except SubsetError:
        return True
    return spec is not None and spec.part > 0 and spec.n is None          # the selection's refusal (core/subset.py: these cells form one part)


def js_truthy(value):
    """Whether the page sends a balance for this JSON value (JS truthiness; Python reads {} as falsy)."""
    if value is None or value is False or value == "" or value == []:       # [] is truthy in JS, but the page sends String([]) = "" and drops it
        return False
    return value != 0 if isinstance(value, (int, float)) else True


def step_of(given):
    return build_subset(given, True, BIG, SITE)


def has_where(answer):
    return bool(answer["kept"] and answer["kept"].get("where"))


def test_the_adapter_agrees_with_the_page_or_stops_by_name(page_answers):
    assert len(page_answers) >= 300
    agree = stop = 0
    for text, answer in page_answers:
        step = step_of(json.loads(text))
        kind, got = adapter_outcome(step)
        if kind == "stop":
            assert got in ("SubsetValueDropped", "PartRefused"), (text, got)
            if got == "PartRefused":
                assert step.get("part") is not None, (text, got)
            stop += 1
            continue
        if kind == "none":
            # no number is fine where the page keeps a filter; where the page and the server take a subset without one, it must compute
            assert "kept" not in answer or has_where(answer) or server_refuses(answer), ("the adapter computed nothing for a plain subset", text)
            stop += 1
            continue
        # computed: the page must keep this subset, the server must take it, and both must mean the same rows
        assert "kept" in answer, ("the page drops this subset but the adapter computed it", text, got)
        assert not server_refuses(answer), ("the server refuses this subset but the adapter computed it", text, answer["param"], got)
        page = answer["kept"]
        n, seed, balanced, part = got
        assert (n is None and page["n"] is None) or (n is not None and page["n"] is not None and float(page["n"]) == float(n)), (text, page, got)
        assert page["seed"] == seed, (text, page, got)
        assert balanced == bool(page.get("balance")), (text, page, got)
        assert float(page.get("part", 0)) == float(part), (text, page, got)
        agree += 1
    assert agree + stop == len(page_answers)
    assert agree >= 20 and stop >= 100, (agree, stop)
    print("subset differential: %d cases, %d agree, %d stop" % (len(page_answers), agree, stop))


def test_the_page_drops_or_the_server_refuses_every_stop(page_answers):
    """The reverse: a stop is never a subset both the page and the server take (a valid subset must compute). One stop stays by design: a
    balance that is no text but is truthy (the page sends String(balance), a column the document did not name)."""
    wrongly_stopped = []
    for text, answer in page_answers:
        given = json.loads(text)
        kind, got = adapter_outcome(step_of(given))
        by_design = js_truthy(given.get("balance")) and not isinstance(given.get("balance"), str)
        if kind == "stop" and "kept" in answer and not server_refuses(answer) and not by_design:
            wrongly_stopped.append((text, got))
    assert wrongly_stopped == []


def test_a_subset_that_is_no_object_is_every_cell_or_the_default_as_the_page_reads_it():
    """build._subset: "all" and null are every cell (written explicitly); what the page drops (a list, a number, "auto", ...) opens the site default.
    The page's own answer comes from subset.js under node; the stored step must not claim another."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed: the page's subset.js cannot run")
    script = NODE_SCRIPT % json.dumps(SUBSET_JS.as_uri())
    done = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(NON_OBJECT), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    answers = json.loads(done.stdout)
    for text, answer in zip(NON_OBJECT, answers):
        step = step_of(json.loads(text))
        if "kept" in answer:
            assert answer["kept"] is None and step["n"] is None and step["default"] is False, (text, answer, step)
        else:
            assert step["default"] is True and step["n"] == SITE["subset_size"], (text, answer, step)
