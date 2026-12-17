"""Differential test of the export's stored-subset check against the page's own code (static/js/utils/subset.js, run under node).

For each of a fixed, seeded set of subsets (>= 300; mixes of ``n``, ``seed``, ``balance`` and ``part``, each from a pool of valid values and of the
forms the page or the server refuses: strings, bools, 3000.5, whole floats such as 3000.0, huge ints, +-1e400 (JSON.parse reads it as Infinity),
list and object marker strings, null, absent), the page's ``normalizeViewSubset(JSON.parse(text))`` says whether the page keeps the subset and
what it is. The adapter (``subset.rank@1``, with a recording stand-in for the reference) must then do one of two things, never a third:

* agree: it asks for the same effective subset (n, seed, balance or not, part), or
* stop by name: ``SubsetValueDropped`` (``PartRefused`` too when only the part is the fault).

It must stop whenever the page drops the subset (the page then shows the site's default, which the script cannot know) and whenever the server
refuses a subset the page keeps (core/subset.py: n above 2**62, a balance that is no non-empty text, a part above 0 without an n, a part above
2**62). The seed (20261216) fixes the generated cases. Skipped only when ``node`` is missing.
"""
import json
import pathlib
import random
import shutil
import subprocess

import numpy as np
import pytest

from annzarro.agent.plotspec.adapters import bins
from annzarro.tests.agent.plotspec.adapter_util import load, make_ctx, ref_module

ROOT = pathlib.Path(__file__).resolve().parents[4]
SUBSET_JS = ROOT / "static" / "js" / "utils" / "subset.js"
ABSENT = object()
SEED = 20261216
N_CELLS = 100

N_POOL = ["null", "1", "2", "100", "3000", "3000.0", "100.0", "1e3", "3000.5", "0", "-1", "-5", '"3000"', '"100"', "true", "false", str(2 ** 62),
          str(2 ** 62 + 1), str(2 ** 70), str(10 ** 400), "1e400", "-1e400", "1e300", '"<list of 1000>"', '"<object of 2>"', "[1]", "{}"]
SEED_POOL = ["0", "7", "7.0", "2147483648.0", str(2 ** 32 - 1), str(2 ** 32), str(2 ** 33), str(2 ** 64), "-1", "1.5", '"7"', "true", "null", "1e400",
             '"<list of 3>"', ABSENT]
BALANCE_POOL = [ABSENT, "null", '"population"', '""', "5", "true", "false"]
PART_POOL = [ABSENT, "null", "0", "1", "2", "1.0", "1.5", "-1", '"1"', "true", "1e400", str(2 ** 62), str(2 ** 70)]


def subset_texts():
    """The generated subsets as JSON text, in a fixed order: one pool varied at a time, then seeded random mixes of all four."""
    def text(n, seed, balance, part):
        fields = [("n", n), ("seed", seed), ("balance", balance), ("part", part)]
        return "{" + ", ".join('"%s": %s' % (k, v) for k, v in fields if v is not ABSENT) + "}"

    out = [text(n, "0", ABSENT, ABSENT) for n in N_POOL]
    out += [text("100", s, ABSENT, ABSENT) for s in SEED_POOL] + [text("null", s, ABSENT, ABSENT) for s in SEED_POOL]
    for n in ("100", "null"):
        out += [text(n, "0", b, ABSENT) for b in BALANCE_POOL] + [text(n, "0", ABSENT, p) for p in PART_POOL]
    rng = random.Random(SEED)
    for _ in range(300):
        out.append(text(rng.choice(N_POOL), rng.choice(SEED_POOL), rng.choice(BALANCE_POOL), rng.choice(PART_POOL)))
    return list(dict.fromkeys(out))


NODE_SCRIPT = """
import { normalizeViewSubset } from %s;
const texts = JSON.parse(await new Promise(r => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => r(s)); }));
console.log(JSON.stringify(texts.map(t => { const v = normalizeViewSubset(JSON.parse(t)); return v === undefined ? {dropped: true} : {kept: v}; })));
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
    assert len(seen) == 1
    return "computed", seen[0]


def server_refuses(step):
    """What core/subset.py refuses that the page keeps (checked on the exact Python values)."""
    n, balance, part = step.get("n"), step.get("balance"), step.get("part")
    if n is not None and n > 2 ** 62:
        return True
    if balance is not None and (not isinstance(balance, str) or not balance):
        return True
    if part is not None and part > 0 and (n is None or part > 2 ** 62):
        return True
    return False


def test_the_adapter_agrees_with_the_page_or_stops_by_name(page_answers):
    assert len(page_answers) >= 300
    agree = stop = 0
    for text, answer in page_answers:
        step = json.loads(text)
        kind, got = adapter_outcome(step)
        if kind == "stop":
            assert got in ("SubsetValueDropped", "PartRefused"), (text, got)
            if got == "PartRefused":
                part = step.get("part")
                assert part is not None, (text, got)
            stop += 1
            continue
        # computed: the page must keep this subset, the server must take it, and both must mean the same rows
        assert "kept" in answer, ("the page drops this subset but the adapter computed it", text, got)
        assert not server_refuses(step), ("the server refuses this subset but the adapter computed it", text, got)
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
    """The reverse: a stop is never a subset both the page and the server take (a valid subset must compute)."""
    wrongly_stopped = []
    for text, answer in page_answers:
        step = json.loads(text)
        kind, got = adapter_outcome(step)
        if kind == "stop" and "kept" in answer and not server_refuses(step):
            wrongly_stopped.append((text, got))
    assert wrongly_stopped == []
